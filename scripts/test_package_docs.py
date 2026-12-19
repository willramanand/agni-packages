"""Local package documentation must link to real pages and unique anchors."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_package_docs import check_site, check_warnings, doc_warnings


class SiteTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.site = Path(folder.name)
        (self.site / "search-index.js").write_text("[]")
        (self.site / "all.html").write_text('<a href="index.html">index</a>')
        (self.site / "t").mkdir()
        self.page = self.site / "t/Key.html"
        self.page.write_text('<a href="../all.html">items</a><p id="eq()">method</p>')
        self.index = self.site / "index.html"
        self.index.write_text('<a href="t/Key.html#eq%28%29">method</a>')

    def test_relative_and_external(self):
        self.assertEqual(check_site(self.site), 3)
        self.index.write_text('<a href="https://example.invalid/a#b">external</a>')
        self.assertEqual(check_site(self.site), 3)

    def test_warnings_block_publication_and_preserve_report(self):
        output = self.site / "warnings.txt"
        check_warnings(set(), output)
        self.assertEqual(output.read_text(), "")
        warning = "example/src/lib.agni:1:1: warning W0706: missing failure case"
        with self.assertRaisesRegex(ValueError, "W0706"):
            check_warnings({warning}, output)
        self.assertEqual(output.read_text(), warning + "\n")
        with self.assertRaisesRegex(ValueError, "W0706"):
            check_warnings({warning}, None)

    def test_dangling(self):
        for path in ("#missing", "t/Key.html#eq", "t/Other.html", "../all.html"):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "unresolved link"):
                self.index.write_text(f'<a href="{path}">item</a>')
                check_site(self.site)

    def test_duplicates(self):
        self.page.write_text('<div id="eq"></div><section id="eq"></section>')
        with self.assertRaisesRegex(ValueError, "duplicate anchor"):
            check_site(self.site)

    def test_warning_inventory(self):
        root = self.site / "packages"
        source = root / "example" / "src" / "lib.agni"
        row = ":10:5: warning W0706: missing failure documentation"
        text = f"{source}{row}\n{source}{row}\n{self.site / 'std.agni'}{row}\n"
        text += f"{source}:4:6: warning W0927: unused\n"
        self.assertEqual(doc_warnings(text.encode(), root), {"example/src/lib.agni" + row})

    def test_incomplete(self):
        (self.site / "search-index.js").unlink()
        with self.assertRaisesRegex(ValueError, "missing documentation"):
            check_site(self.site)


if __name__ == "__main__":
    unittest.main()
