"""Local package documentation must link to real pages and unique anchors."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_package_docs as docs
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

    def test_parallel_main_aggregates_deterministically(self):
        pkg_a = self.site / "pkg_a"
        pkg_b = self.site / "pkg_b"
        pkg_a.mkdir()
        pkg_b.mkdir()
        warnings_file = self.site / "warnings.txt"
        barrier = threading.Barrier(2, timeout=5)

        def fake_run(cmd, cwd, capture_output, timeout):
            self.assertIn("-j", cmd)
            self.assertEqual(cmd[cmd.index("-j") + 1], "1")
            out_dir = Path(cmd[cmd.index("--out") + 1])
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / "search-index.js").write_text("[]")
            (out_dir / "all.html").write_text('<a href="index.html">index</a>')
            (out_dir / "index.html").write_text('<a href="all.html">all</a>')
            if cwd == pkg_b:
                (out_dir / "extra.html").write_text('<a href="index.html">index</a>')
            barrier.wait()
            return subprocess.CompletedProcess(cmd, 0, b"", b"")

        output = io.StringIO()
        with patch.object(docs, "public_roots", return_value=[pkg_a, pkg_b]), \
                patch.object(docs.subprocess, "run", side_effect=fake_run), \
                redirect_stdout(output):
            docs.main(["--agni", __file__, "--jobs", "2", "--warnings", str(warnings_file)])
        text = output.getvalue()
        self.assertLess(text.index("pkg_a: 2 HTML pages"), text.index("pkg_b: 3 HTML pages"))
        self.assertIn("Checked 5 HTML pages across 2 packages", text)
        self.assertEqual(warnings_file.read_text(), "")

    def test_parallel_main_propagates_failure_and_invalid_jobs(self):
        pkg_a = self.site / "pkg_a"
        pkg_b = self.site / "pkg_b"
        pkg_a.mkdir()
        pkg_b.mkdir()

        def failing_run(cmd, cwd, capture_output, timeout):
            if cwd == pkg_b:
                return subprocess.CompletedProcess(cmd, 1, b"", b"error doc failed\n")
            out_dir = Path(cmd[cmd.index("--out") + 1])
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / "search-index.js").write_text("[]")
            (out_dir / "all.html").write_text('<a href="index.html">index</a>')
            (out_dir / "index.html").write_text('<a href="all.html">all</a>')
            return subprocess.CompletedProcess(cmd, 0, b"", b"")

        with patch.object(docs, "public_roots", return_value=[pkg_a, pkg_b]), \
                patch.object(docs.subprocess, "run", side_effect=failing_run), \
                redirect_stdout(io.StringIO()), \
                self.assertRaisesRegex(RuntimeError, "documentation failed for pkg_b"):
            docs.main(["--agni", __file__, "--jobs", "2"])

        for bad in ("0", "-2"):
            with self.subTest(bad=bad), self.assertRaises(SystemExit) as ctx:
                docs.main(["--agni", __file__, "--jobs", bad])
            self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
