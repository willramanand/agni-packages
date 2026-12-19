"""Offline first-party release checks. Network I/O is replaced at the boundary."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import tomllib
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parent))
import publish_package as pub


def package(files, path, name, extra="", description="Example package for testing."):
    prefix = f"packages/{path}/"
    desc_line = f'description = {json.dumps(description)}\n' if description is not None else ""
    text = f'[package]\nname = "{name}"\nversion = "0.3.0"\nentry = "src/lib.agni"\n{desc_line}{extra}'
    files[prefix + "agni.toml"] = text.encode()
    files[prefix + "src/lib.agni"] = b"module lib;\n"
    if "/" not in path:
        files[prefix + "README.md"] = b"# Example\n"


def fixture():
    files = {}
    package(files, "rhift", "rhift", """
[dependencies]
rhift_d3d12 = {path="bindings/d3d12", version="0.3.0"}
rhift_vulkan = {path="bindings/vulkan"}
""")
    package(files, "rhift/bindings/d3d12", "rhift_d3d12")
    package(files, "rhift/bindings/vulkan", "rhift_vulkan")
    package(files, "rhift/samples/example", "example")
    package(files, "rhift/window", "rhift_window")
    files["packages/rhift/bindings/README.md"] = b"# Regeneration"
    package(files, "http-conditional", "http-conditional", "[features]\nfast=[]\n")
    package(files, "weft", "weft", """
[target.windows-x64]
libraries = ['advapi32']
[dependencies]
http_conditional = { path='../http-conditional', features=['fast'], default_features=false } # alias
""")
    files["packages/weft/agni.lock"] = b"not part of release"
    files["packages/weft/README.md"] = (
        b"[code](src/lib.agni#fn) [dir](src/) ![test](diagram.png)\n"
        b"[outside](../rhift/README.md) [anchor](#local) [remote](https://example.org/)\n"
        b"~~~text\n[example](literal)\n~~~\n")
    files["packages/weft/diagram.png"] = b"sample"
    return files


def unpack(a):
    with tarfile.open(fileobj=io.BytesIO(a.data), mode="r:gz") as t:
        return {item.name: t.extractfile(item).read() for item in t}


def response(doc, status=200):
    stream = io.BytesIO(json.dumps(doc).encode())
    stream.status = status
    return stream


def metadata(a, **extras):
    row = dict(version=a.version, yanked=False, size_bytes=len(a.data), archive_sha256=a.digest)
    row.update(extras)
    return response({"package": {"name": a.name}, "versions": [row]})


def error(status, code):
    return HTTPError("https://example.org", status, code, {}, response({"error": code}))


class PublisherTest(unittest.TestCase):
    def setUp(self):
        self.files = fixture()
        self.net = self.enterContext(patch.object(pub.urllib.request, "urlopen",
                                                  side_effect=AssertionError("unexpected network")))
        self.sign = self.enterContext(patch.object(pub, "publish_request",
                                                   side_effect=AssertionError("unexpected publish")))

    def test_inventory_aliases_and_order(self):
        plan = pub.plan(self.files, "all", "packages-v0.3.0")
        names = [a.name for a in plan]
        self.assertEqual(set(names), {"rhift", "rhift_d3d12", "rhift_vulkan", "weft", "http-conditional"})
        self.assertLess(names.index("rhift_d3d12"), names.index("rhift"))
        self.assertLess(names.index("rhift_vulkan"), names.index("rhift"))
        self.assertLess(names.index("http-conditional"), names.index("weft"))
        for a in plan:
            files = unpack(a)
            self.assertNotIn("agni.lock", files)
            self.assertIn("README.md", files)
            doc = tomllib.loads(files["agni.toml"].decode())
            if a.name == "weft":
                self.assertEqual(doc["dependencies"]["http_conditional"], {
                    "package": "http-conditional", "version": "^0.3.0",
                    "default_features": False, "features": ["fast"]})
                self.assertEqual(doc["target"]["windows-x64"]["libraries"], ["advapi32"])
            if a.name == "rhift":
                self.assertEqual(doc["dependencies"]["rhift_vulkan"], {"version": "^0.3.0"})

    def test_local_policy_is_not_published(self):
        expected = pub.plan(self.files, "all")
        configured = {**self.files, **{
            name.removesuffix("agni.toml") + "agni-lint.toml": b'profile = "strict"\n'
            for name in self.files if name.endswith("/agni.toml")
        }}
        self.assertEqual(pub.plan(configured, "all"), expected)

    def test_doc_links_and_reproducibility(self):
        a = pub.plan(self.files, "weft", "weft-v0.3.0")[-1]
        b = pub.plan(dict(reversed(self.files.items())), "weft")[-1]
        self.assertEqual(a.data, b.data)
        self.assertEqual(sha256(a.data).hexdigest(), a.digest)
        readme = unpack(a)["README.md"].decode()
        for item in ("/blob/packages-v0.3.0/packages/weft/src/lib.agni#fn",
                     "/tree/packages-v0.3.0/packages/weft/src",
                     "raw.githubusercontent.com/willramanand/agni-packages/packages-v0.3.0/packages/weft/diagram.png",
                     "/blob/packages-v0.3.0/packages/rhift/README.md",
                     "[anchor](#local)", "[remote](https://example.org/)", "[example](literal)"):
            self.assertIn(item, readme)
        self.assertNotIn(b"github", self.files["packages/weft/README.md"])

    def test_fail_closed(self):
        key = "packages/weft/agni.toml"
        for value in ("path='../../missing'", "path='../http-conditional',version='0.1.0'",
                      "path='../http-conditional',package='different'", "git='git.example.org'",
                      "path='../http-conditional',features=['unknown']", "path='.'"):
            with self.subTest(value=value), self.assertRaises(pub.Invalid):
                files = dict(self.files)
                files[key] = files[key].split(b"[dependencies]")[0] + (
                    "[dependencies]\nbad={" + value + "}\n").encode()
                pub.plan(files, "all")
        for target, tag in (("other", None), ("all", "packages-v0.2.0"), ("weft", "rhift-v0.3.0")):
            with self.subTest(tag=tag), self.assertRaises(pub.Invalid):
                pub.plan(self.files, target, tag)
        for path in ("packages/rhift/bindings/vulkan/agni.toml", "packages/weft/src/lib.agni",
                     "packages/weft/diagram.png"):
            with self.subTest(path=path), self.assertRaises(pub.Invalid):
                pub.plan({k: v for k, v in self.files.items() if k != path}, "all")
        package(self.files, "duplicate", "http_conditional")
        with self.assertRaisesRegex(pub.Invalid, "conflicting"):
            pub.plan(self.files, "all")

    def test_bad_paths_names_and_sizes(self):
        for path in ("con.txt", "foo/.git/a", ".env.local", "../bar", "/bar", "x.", "a" * 513,
                     "ReadMe.md", "SRC/child", "src", ".environment", "foo?bar", "foo:stream", "nul.txt"):
            with self.subTest(path=path), self.assertRaises(pub.Invalid):
                pub.plan({**self.files, "packages/weft/" + path: b"x"}, "weft")
        for name in ("std", "UPPER", "bad--name", "_bad", "bad_", "a" * 65):
            with self.subTest(name=name), self.assertRaises(pub.Invalid):
                pub.checked_name(name)
        for version in ("v0.3.0", "0.3", "0.03.0", "0.3.0+build", "0.3.0-", "0.3.0-01"):
            with self.subTest(version=version), self.assertRaises(pub.Invalid):
                pub.checked_version(version)
        for cap in ("MAX_FILES", "MAX_FILE", "MAX_GZIP", "MAX_TAR", "MAX_MANIFEST"):
            with self.subTest(cap=cap), patch.object(pub, cap, 1), self.assertRaises(pub.Invalid):
                pub.plan(self.files, "weft")

    def test_git_snapshot_only(self):
        self.files["packages/weft/agni-lint.toml"] = b'profile = "strict"\n'
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w") as tree:
            for path, payload in self.files.items():
                entry = tarfile.TarInfo(path)
                entry.size = len(payload)
                tree.addfile(entry, io.BytesIO(payload))
        with tempfile.TemporaryDirectory() as tmp, patch.object(pub.subprocess, "call", return_value=0), \
                patch.object(pub.subprocess, "check_output", side_effect=[b"abc\n", data.getvalue()]) as git:
            Path(tmp, "packages").mkdir()
            Path(tmp, "packages", "untracked").write_text("ignored")
            tracked = pub.tracked_files(Path(tmp))
            self.assertNotIn("packages/untracked", tracked)
            self.assertNotIn("packages/weft/agni.lock", tracked)
            self.assertNotIn("packages/weft/agni-lint.toml", tracked)
            self.assertEqual(git.call_args.args[0][-3:], ["abc", "--", "packages"])
        with patch.object(pub.subprocess, "call", return_value=1), \
                patch.object(pub.subprocess, "check_output", return_value=b"abc\n"), \
                self.assertRaises(pub.Invalid):
            pub.tracked_files(Path(tmp))

    def test_public_metadata(self):
        a = pub.plan(self.files, "weft")[-1]
        base = pub.DEFAULT_REGISTRY
        self.net.side_effect = [metadata(a), error(404, "not_found"),
                                metadata(a, archive_sha256="d" * 64), metadata(a, yanked=True),
                                metadata(a, size_bytes=0), response({"versions": []})]
        self.assertTrue(pub.published(base, a))
        self.assertFalse(pub.published(base, a))
        for _ in range(4):
            with self.assertRaises(pub.Invalid):
                pub.published(base, a)

    def test_concurrent_replay_and_receipts(self):
        a = pub.plan(self.files, "weft")[-1]
        self.sign.side_effect = None
        self.net.side_effect = [
            error(409, "version_exists"), metadata(a),
            error(409, "conflict"), metadata(a, archive_sha256="d" * 64),
            error(409, "canonical_name_conflict"),
            response({}, 201),
            response(dict(name=a.name, version=a.version, size_bytes=len(a.data), archive_sha256=a.digest), 201)]
        with redirect_stdout(io.StringIO()):
            pub.upload(pub.DEFAULT_REGISTRY, a)
            with self.assertRaises(pub.Invalid):
                pub.upload(pub.DEFAULT_REGISTRY, a)
            with self.assertRaises(HTTPError):
                pub.upload(pub.DEFAULT_REGISTRY, a)
            with self.assertRaises(pub.Invalid):
                pub.upload(pub.DEFAULT_REGISTRY, a)
            pub.upload(pub.DEFAULT_REGISTRY, a)

    def test_description_validation_source_and_staged(self):
        cases = [
            ("missing", None),
            ("empty", ""),
            ("whitespace", "   \t\n  "),
            ("ascii-1025", "a" * 1025),
            ("utf8-1026", "é" * 513),
        ]
        for label, bad in cases:
            with self.subTest(source=label):
                files = dict(self.files)
                package(files, "bad-desc", "bad-desc", description=bad)
                with self.assertRaises(pub.Invalid) as ctx:
                    pub.plan(files, "bad-desc")
                msg = str(ctx.exception)
                self.assertIn("description", msg)
                self.assertIn("agni.toml", msg)
                self.assertIn("source manifest", msg)
        for label, bad in (*cases, ("non-string", 42)):
            with self.subTest(staged=label):
                doc = {"package": {"name": "weft", "version": "0.3.0", "entry": "src/lib.agni"}}
                if bad is not None:
                    doc["package"]["description"] = bad
                pkg = pub.Package("packages/weft", "weft", "0.3.0", doc)
                with self.assertRaises(pub.Invalid) as ctx:
                    pub.pack(pkg, self.files)
                msg = str(ctx.exception)
                self.assertIn("description", msg)
                self.assertIn("agni.toml", msg)
                self.assertIn("staged manifest", msg)
        exact_files = dict(self.files)
        package(exact_files, "exact-desc", "exact-desc", description="é" * 512)
        archive = pub.plan(exact_files, "exact-desc")[-1]
        staged = tomllib.loads(unpack(archive)["agni.toml"].decode())
        self.assertEqual(len(staged["package"]["description"].encode("utf-8")), 1024)

    def test_cli_no_writes_before_full_validation(self):
        with patch.object(pub, "tracked_files", return_value=self.files), patch.object(pub, "upload") as send, \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            with tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp, "output")
                self.assertEqual(pub.main(["all", "--dry-run", "--out", str(out)]), 0)
                self.assertEqual(len(list(out.glob("*.tar.gz"))), 5)
                self.net.assert_not_called()
            with patch.object(pub, "published", return_value=False):
                self.assertEqual(pub.main(["all", "--check-registry"]), 0)
                self.assertEqual(pub.main(["weft"]), 1)
            with patch.object(pub, "published", side_effect=[False, False, pub.Invalid("conflict")]):
                self.assertEqual(pub.main(["all"]), 1)
            with patch.object(pub, "published", return_value=True):
                self.assertEqual(pub.main(["all"]), 0)
            send.assert_not_called()
            with patch.object(pub, "published", return_value=False):
                self.assertEqual(pub.main(["all"]), 0)
            self.assertEqual([call.args[1].name for call in send.call_args_list],
                             [a.name for a in pub.plan(self.files, "all")])


if __name__ == "__main__":
    unittest.main()
