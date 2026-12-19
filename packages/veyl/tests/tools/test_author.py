"""Idempotent UIX formatting and migration through the native CLI."""
from __future__ import annotations

import json
from pathlib import Path
import os
import struct
import subprocess
import zlib
import tempfile
import unittest

from test_event_host import compiler
from test_migrate import snapshot


class Authoring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.exe = compiler(Path(tmp.name))

    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="UIX authors ")
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.main = self.root / "Main.uix"
        self.manifest = self.root / "veyl.json"

    def invoke(self, *args, status=0):
        p = subprocess.run([self.exe, *args], capture_output=True, cwd=self.root, timeout=45)
        self.assertEqual(p.returncode, status, (p.stdout, p.stderr))
        return p.stdout.decode()

    def test_legacy_line_comments_and_nested_handler(self):
        self.manifest.write_bytes(b'{"components":["Main.uix"]}')
        before = (
            '@component demo.Main\n@state i64 hits = 0\n'
            '@event hit(i64 id)\n'
            '<button disabled="@hits > 2 // guard" '
            'on:click="if (hits < 2) { hits = hits + 1; emit hit(hits) } else { hits = 0 } // tail">'
            'Zoë@@example.org {count} @((hits + 1) * 2) @* {{ignored}} *@</button>\n'
        )
        self.main.write_bytes(before.replace('\n', '\r\n').encode("utf-8-sig"))
        self.invoke("build", "veyl.json", "-o", "before.uib")
        previous = snapshot(self.root)
        options = ('migrate', 'veyl.json', '--to', '2', '--json')
        changes = json.loads(self.invoke(*options, '--check'))['changes']
        self.assertEqual(snapshot(self.root), previous)
        self.assertEqual(json.loads(self.invoke(*options, '--write'))['changes'], changes)
        migrated = self.main.read_bytes().decode()
        self.assertIn('disabled={hits > 2 // guard\r\n}', migrated)
        self.assertIn('on:click={if (hits < 2) { hits = hits + 1; emit hit(hits) } else { hits = 0 } // tail\r\n}', migrated)
        self.assertIn('Zoë@example.org {{count}} {(hits + 1) * 2} @* {{ignored}} *@', migrated)
        # SEC_COMP stores the source edition, and the header CRC covers it.
        # Every other byte (rendered text, handlers, attributes, IDs) is equal.
        self.invoke("build", "veyl.json", "-o", "after.uib")
        bundle = bytearray(previous[Path("before.uib")])
        sections, = struct.unpack_from("<I", bundle, 20)
        comp, = [offset for kind, flags, offset, size in
                 struct.iter_unpack("<IIII", bundle[64:64 + 16 * sections]) if kind == 4]
        edition = comp + 8 + 16 + 4
        self.assertEqual(struct.unpack_from("<H", bundle, edition), (1,))
        struct.pack_into("<H", bundle, edition, 2)
        struct.pack_into("<I", bundle, 52, 0)
        struct.pack_into("<I", bundle, 52, zlib.crc32(bundle))
        self.assertEqual((self.root/"after.uib").read_bytes(), bundle)
        (self.root/"after.uib").unlink()
        self.assertEqual(json.loads(self.invoke(*options, '--check'))['changes'], [])
        self.invoke(*options, '--rollback')
        self.assertEqual(snapshot(self.root), previous)

    def test_standalone_and_inferred_edition_format(self):
        css = '<style>\n.primary { background-color: #3366ffff; }\n</style>\n'
        for version, head, declaration, wanted, child in [
            (1, '', '@state   i64    n=0', '@state i64 n = 0', '@(n + 1)'),
            (1, '@ui 1\n', '@state   i64    n=0', '@state i64 n = 0', '@n'),
            (2, '@ui 2\n', '@state  n  :   i64=0', '@state n: i64 = 0', '{(n + 1)}'),
            (2, '', '@state  n=0', '@state n = 0', '{n}'),
        ]:
            with self.subTest(version=version, header=head):
                if not head and version == 2:
                    self.manifest.write_text('{"uiVersion":2,"components":["Main.uix"]}', encoding="utf-8")
                elif head and version == 1:
                    self.manifest.write_text('{"uiVersion":2,"components":["Main.uix"]}', encoding="utf-8")
                else:
                    self.manifest.unlink(missing_ok=True)
                node = '<text>📚 &#64; hello  ' + child + ' @*{ignored}*@</text>'
                raw = (head + '@component  demo.Main\n' + declaration + '\n'
                       '<column>\n <row   class = "primary" >\n' + node + '\n    </row>\n</column>\n' + css)
                self.main.write_bytes(raw.replace('\n', '\r\n').encode('utf-8-sig'))
                self.invoke('build', 'Main.uix', '-o', 'before.uib')
                before = snapshot(self.root)
                check = json.loads(self.invoke('fmt', 'Main.uix', '--check', '--json', status=1))
                self.assertTrue(check["changes"])
                self.assertEqual(snapshot(self.root), before)
                applied = json.loads(self.invoke('fmt', 'Main.uix', '--write', '--json'))
                self.assertEqual(check["changes"], applied["changes"])
                expected = (head + '@component demo.Main\n' + wanted + '\n'
                            '<column>\n    <row class="primary">\n        ' + node + '\n    </row>\n</column>\n' + css)
                self.assertEqual(self.main.read_bytes(), expected.replace('\n', '\r\n').encode('utf-8-sig'))
                formatted = snapshot(self.root)
                self.assertEqual(json.loads(self.invoke('fmt', 'Main.uix', '--check', '--json'))["changes"], [])
                self.invoke('fmt', 'Main.uix', '--write')
                self.assertEqual(snapshot(self.root), formatted)
                self.invoke('build', 'Main.uix', '-o', 'after.uib')
                self.assertEqual((self.root/'before.uib').read_bytes(), (self.root/'after.uib').read_bytes())

    def test_manifest_ownership_and_fixture_bytes(self):
        self.manifest.write_bytes(b'{"uiVersion":2,"packages":{"dep":"nested"},"components":["Main.uix","Legacy.uix","nested/Child.uix"]}')
        other = self.root / 'nested'
        other.mkdir()
        (other/'veyl.json').write_bytes(b'{"components":["Child.uix"]}')
        (other/'Child.uix').write_bytes(b'@component    nested.Child\n<text>Old</text>\n')
        outside = snapshot(other)
        self.main.write_bytes(b'@component demo.Main\n@state   n=0\n<button   on:click = {n += 1} >Save</button>\n')
        legacy = self.root/'Legacy.uix'
        legacy.write_bytes(b'@ui 1\n@component    demo.Legacy\n<text>v1</text>\n')
        self.invoke("fmt", "Main.uix", "--write")
        self.assertIn('on:click={n += 1}>', self.main.read_text())
        self.assertIn('    demo.Legacy', legacy.read_text())
        self.invoke("fmt", "veyl.json", "--write")
        self.assertIn('@component demo.Legacy', legacy.read_text())
        self.assertEqual(snapshot(other), outside)
        self.invoke("fmt", "veyl.json", "--check")

    def test_inferred_name_with_implicit_default_slot(self):
        self.manifest.write_bytes(b'{"uiVersion":2,"namespace":"demo","sourceRoot":".","components":["Main.uix"]}')
        self.main.write_bytes(b'@slot\n<slot/>\n')
        self.invoke("check", "veyl.json")
        self.invoke("fmt", "veyl.json", "--check")
        self.invoke("build", "veyl.json", "-o", "main.uib", "--meta-dir", "metadata")
        metadata, = list((self.root/'metadata').rglob('*.meta.json'))
        doc = json.loads(metadata.read_bytes())
        slot, = [entry for entry in doc['source']['declarations'] if entry['kind'] == 'content_slot']
        self.assertEqual((slot['start'], slot['end']), (0, 5))
        self.assertTrue(slot["name"].endswith(".default"))

    def test_direct_type_module_is_not_a_mountable_component(self):
        self.main.write_bytes(b'@ui 2\n@module   demo.types\n@record Row { id:i64; label :string }\n')
        self.invoke("fmt", "Main.uix", "--write")
        self.assertEqual(self.main.read_bytes(),
                         b'@ui 2\n@module demo.types\n@record Row { id: i64; label: string }\n')
        self.invoke("fmt", "Main.uix", "--check")
        self.invoke("build", "Main.uix", "-o", "unexpected.uib", status=1)
        self.assertFalse((self.root/'unexpected.uib').exists())

    def test_formatter_invalid_mode_and_partial_write_undo(self):
        self.manifest.write_bytes(b'{"uiVersion":2,"components":["A.uix","B.uix"]}')
        a, b = self.root/"A.uix", self.root/"B.uix"
        a.write_bytes(b'@component   demo.A\n<text>A</text>')
        b.write_bytes(b'@component   demo.B\n<text>B</text>')
        original = snapshot(self.root)
        for flags in [[], ["--check", "--write"], ["--write", "--unknown"]]:
            self.invoke("fmt", "veyl.json", *flags, status=1)
            self.assertEqual(snapshot(self.root), original)
        if os.name == 'nt':
            with b.open("rb"):
                error = json.loads(self.invoke("fmt", "veyl.json", "--write", "--json", status=1))
            self.assertIn('cannot write', error['message'])
            self.assertEqual(snapshot(self.root), original)

    def test_invalid_edition_blocks_all_writes(self):
        self.manifest.write_bytes(b'{"components":["Main.uix","Bad.uix"]}')
        self.main.write_bytes(b'@component   demo.Main\n<text>ok</text>\n')
        bad = self.root/'Bad.uix'
        for prefix in [b"@ui 3", b"@ui 1\n@ui 2", b"@component demo.Bad\n@ui 1"]:
            bad.write_bytes(prefix + b'\n@component demo.Bad\n<text>ok</text>\n')
            before = snapshot(self.root)
            report = json.loads(self.invoke("fmt", "veyl.json", "--write", "--json", status=1))
            self.assertFalse(report["ok"])
            self.assertEqual(report["code"], "UI1001")
            self.assertEqual(Path(report["path"]), bad)
            self.assertEqual(snapshot(self.root), before)


if __name__ == "__main__":
    unittest.main()
