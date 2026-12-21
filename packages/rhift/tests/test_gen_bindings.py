"""Unit and trust-boundary refusal tests for tools/gen-bindings.py."""
import hashlib
import importlib.util
import json
import sys
import tempfile
import tomllib
import unittest
from unittest import mock
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("gen_bindings", REPO / "tools" / "gen-bindings.py")
GB = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(GB)


class TestVkXmlTrustBoundaries(unittest.TestCase):
    def _parse(self, payload: bytes):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "vk.xml"
            p.write_bytes(payload)
            return GB.parse_vk_xml_contracts(p)

    def test_refuses_ascii_doctype(self):
        xml = b'<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY x "y">]><registry>&x;</registry>'
        with self.assertRaises(GB.Refused):
            self._parse(xml)

    def test_refuses_utf16le_doctype_entity(self):
        text = '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE foo [<!ENTITY x "bar">]><registry>&x;</registry>'
        with self.assertRaises(GB.Refused):
            self._parse(text.encode("utf-16-le"))

    def test_refuses_utf16be_doctype_entity(self):
        text = '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE foo [<!ENTITY x "bar">]><registry>&x;</registry>'
        with self.assertRaises(GB.Refused):
            self._parse(text.encode("utf-16-be"))

    def test_refuses_excessive_depth(self):
        deep = b"<registry>" + b"<a>" * 70 + b"</a>" * 70 + b"</registry>"
        with self.assertRaises(GB.Refused):
            self._parse(deep)

    def test_refuses_non_registry_root(self):
        with self.assertRaises(GB.Refused):
            self._parse(b"<not_registry/>")

    def test_accepts_comma_separated_vulkan_api(self):
        xml = (
            b"<registry><commands>"
            b'<command api="vulkansc"><proto><type>void</type> <name>vkFoo</name></proto>'
            b'<param><type>int</type>* <name>pBad</name></param></command>'
            b'<command api="vulkan,vulkanbase"><proto><type>VkResult</type> <name>vkFoo</name></proto>'
            b'<param api="vulkan,vulkanbase">const <type>VkFooInfo</type>* <name>pInfo</name></param>'
            b'<param api="vulkansc">const <type>int</type>* <name>pScOnly</name></param>'
            b"</command></commands></registry>"
        )
        rows = self._parse(xml)
        self.assertEqual(rows, [{"function": "vkFoo", "param": "pInfo", "contract": "nonnull"}])


class TestComSafetyAndLockRefusals(unittest.TestCase):
    def test_refuses_multiline_d3d12_safe_iface_borrow(self):
        bad_cx = """
pub struct ID3D12Device: unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12CommandQueue: unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12CommandAllocator: unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12GraphicsCommandList: unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12Fence: unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12Resource: unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12DescriptorHeap: unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12RootSignature: unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12PipelineState: unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12Debug: unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12InfoQueue: unsafe com::Interface { lpVtbl: const void*; }
pub struct IDXGIFactory4: unsafe com::Interface { lpVtbl: const void*; }
pub struct IDXGIAdapter1: unsafe com::Interface { lpVtbl: const void*; }
pub struct IDXGISwapChain3: unsafe com::Interface { lpVtbl: const void*; }
pub fn ID3D12Device.CreateCommandList(
    pAlloc: &ID3D12CommandAllocator
): i32 { return 0; }
"""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "d3d12.agni"
            p.write_text(bad_cx, encoding="utf-8")
            with self.assertRaises(SystemExit):
                GB.check_d3d12_safety_invariants(p, REPO / "bindings" / "com-overlay.toml")

    def test_refuses_transitive_address_struct_in_safe_wrapper(self):
        bad_cx = """
pub struct ID3D12Device: unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12CommandQueue: unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12CommandAllocator: unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12GraphicsCommandList: unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12Fence: unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12Resource: unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12DescriptorHeap: unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12RootSignature: unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12PipelineState: unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12Debug: unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12InfoQueue: unsafe com::Interface { lpVtbl: const void*; }
pub struct IDXGIFactory4: unsafe com::Interface { lpVtbl: const void*; }
pub struct IDXGIAdapter1: unsafe com::Interface { lpVtbl: const void*; }
pub struct IDXGISwapChain3: unsafe com::Interface { lpVtbl: const void*; }
pub c struct D3D12_VERTEX_BUFFER_VIEW { BufferLocation: D3D12_GPU_VIRTUAL_ADDRESS; }
pub fn ID3D12GraphicsCommandList.IASetVertexBuffers(v: &D3D12_VERTEX_BUFFER_VIEW) {}
"""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "d3d12.agni"
            p.write_text(bad_cx, encoding="utf-8")
            with self.assertRaises(SystemExit):
                GB.check_d3d12_safety_invariants(p, REPO / "bindings" / "com-overlay.toml")

    def test_refuses_d3d12_in_addref_overlay(self):
        bad_overlay = """
schema = 1
[[address]]
type = "D3D12_CPU_DESCRIPTOR_HANDLE"
[[address]]
type = "D3D12_GPU_DESCRIPTOR_HANDLE"
[[address]]
type = "D3D12_GPU_VIRTUAL_ADDRESS"
[[unsafe]]
interface = "IClassFactory"
method = "CreateInstance"
[[unsafe]]
interface = "ICallFactory"
method = "CreateCall"
[[unsafe]]
interface = "IPSFactoryBuffer"
method = "CreateProxy"
[[addref]]
interface = "ID3D12GraphicsCommandList"
method = "SetPipelineState"
reason = "forbidden"
"""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "overlay.toml"
            p.write_text(bad_overlay, encoding="utf-8")
            with self.assertRaises(GB.Refused):
                GB.validate_com_overlay(p)

    def test_refuses_empty_lockfile(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "bindings.lock.json"
            p.write_text(json.dumps({"schema": 2, "files": {}}), encoding="utf-8")
            with self.assertRaises(GB.Refused):
                GB.verify_lock_hashes(p, REPO)


class TestReviewedBindings(unittest.TestCase):
    """Offline checks of all three shipped pairs on either host."""

    @classmethod
    def setUpClass(cls):
        cls.pairs = {}
        for module in GB.RECEIPTS:
            path = GB.binding_path(REPO, module)
            derived = path.read_bytes()
            manifest = path.with_suffix(".bind-c.toml").read_bytes()
            cls.pairs[module] = (GB.recover_raw(module, derived, manifest), derived, manifest)

    def test_native_receipts_and_lossless_derivation(self):
        lock = json.loads(GB.LOCK_FILE.read_bytes())
        self.assertEqual(2, lock["schema"])
        for module, (raw, derived, manifest) in self.pairs.items():
            with self.subTest(module=module):
                self.assertEqual(derived, GB.derive(module, raw, manifest))
                entry = lock["raw_inputs"][module]
                self.assertEqual(entry["sha256"], hashlib.sha256(raw).hexdigest())
                self.assertEqual(entry["bytes"], len(raw))
                self.assertEqual(entry["output"], tomllib.loads(manifest.decode())["output"])
                self.assertNotEqual(entry["sha256"], hashlib.sha256(derived).hexdigest())

    def test_windows_hresult_is_fixed_width_even_on_lp64_hosts(self):
        # HRESULT crosses com::require as an i32, even when the package is
        # typechecked with Linux's 64-bit c_long. Preserve unrelated SDK types.
        raw, derived, _ = self.pairs["d3d12"]
        signatures = (
            b"pub QueryInterface: extern C fn(IUnknown*, (const com::Guid*)?, void**?): i32;",
            b"pub GetDeviceRemovedReason: extern C fn(ID3D12Device*): i32;",
            b"pub DeviceRemovedReason: i32;",
            b"pub type PFN_D3D12_CREATE_DEVICE = extern C fn(IUnknown*?, D3D_FEATURE_LEVEL, (const com::Guid*)?, void**?): i32;",
            b"pub CompleteCall: extern C fn(IAsyncManager*, i32): i32;",
            b"pub fn IAsyncManager.CompleteCall(self: &IAsyncManager, Result_: i32) fails com::HResult {",
            b"pub AddRef: extern C fn(IUnknown*): c_ulong;",
            b"pub left: c_long;",
            b"pub Pull: extern C fn(IPipeLong*, c_long*?, c_ulong, c_ulong*?): i32;",
        )
        for stage, source in (("native", raw), ("derived", derived)):
            with self.subTest(stage=stage):
                lines = {line.strip() for line in source.splitlines()}
                expected_complete = (
                    b"pub fn IAsyncManager.CompleteCall(self: &IAsyncManager, Result_: i32) fails com::HResult {"
                    if stage == "native"
                    else b"pub fn IAsyncManager.CompleteCall(Result_: i32) fails com::HResult {"
                )
                for signature in signatures:
                    target = expected_complete if signature.startswith(b"pub fn IAsyncManager.CompleteCall(") else signature
                    self.assertTrue(target in lines, f"Missing expected SDK signature {target!r}")
                create = [line for line in lines if line.startswith(b"pub extern C fn D3D12CreateDevice(")]
                self.assertEqual(1, len(create))
                self.assertTrue(create[0].endswith(b"): i32;"), create[0])

    def test_preserve_com_moves_and_noncopy_ownership(self):
        raw, derived, manifest = self.pairs["d3d12"]
        moves = [line for line in raw.splitlines() if b"move " in line]
        self.assertTrue(moves)
        self.assertEqual(moves, [line for line in derived.splitlines() if b"move " in line])
        wrappers = [line for line in raw.splitlines() if line.startswith(b"pub struct ")]
        self.assertEqual(216, len(wrappers))
        self.assertEqual(
            [line.replace(b" impl unsafe com::Interface {", b": unsafe com::Interface {") for line in wrappers],
            [line for line in derived.splitlines() if line.startswith(b"pub struct ")],
        )
        for changed in (derived.replace(b"move ", b"", 1), derived + b"ID3D12Device impl Copy;\n"):
            with self.assertRaises(GB.Refused):
                GB.recover_raw("d3d12", changed, manifest)

    def test_vulkan_os_handles_and_plain_traits(self):
        for module, os_name in (("linux", b"linux"), ("win32", b"windows")):
            raw, derived, manifest = self.pairs[module]
            prefix = b'@target::os("' + os_name + b'")\n'
            self.assertIn(prefix + b"module " + module.encode() + b";", derived)
            self.assertIn(b"pub distinct VkBuffer: u64;\nVkBuffer impl Copy;", derived)
            self.assertEqual(4, derived.count(b": Copy, Plain {"))
            self.assertIn(b"pub c struct VkExtent3D: Copy, Plain {", derived)
            with self.assertRaises(GB.Refused):
                GB.recover_raw(module, derived.replace(prefix, b""), manifest)
            with self.assertRaises(GB.Refused):
                GB.recover_raw(module, derived.replace(b": Copy, Plain {", b": Copy {", 1), manifest)
            with self.assertRaises(GB.Refused):
                GB.derive(module, raw, self.pairs["d3d12"][2])

    def test_reject_unreviewed_raw_and_independent_inventory_drift(self):
        raw, _, manifest = self.pairs["linux"]
        with self.assertRaisesRegex(GB.Refused, "raw source"):
            GB.derive("linux", raw + b"\n", manifest)
        with self.assertRaisesRegex(GB.Refused, "manifest"):
            GB.derive("linux", raw, manifest + b"\n")
        for changed in (
            raw.replace(b"pub distinct VkBuffer: u64;", b"pub distinct VkBuffer: u32;"),
            raw + b"pub c struct Extra {\n    value: u32,\n}\n",
            raw.replace(b"pub distinct VkBuffer: u64;", b""),
        ):
            with self.assertRaisesRegex(GB.Refused, "policy drift"):
                GB._apply_traits("linux", changed.decode())

    def test_host_validation_precedes_publication(self):
        # Use the actual reviewed D3D pair, then force the second Windows
        # input to drift. Neither output nor the shared lock may be written.
        def replay(_agni, _work, dest):
            raw, _, manifest = self.pairs[dest.stem]
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(raw if dest.stem == "d3d12" else raw + b"\n")
            dest.with_suffix(".bind-c.toml").write_bytes(manifest)

        with tempfile.TemporaryDirectory() as td, mock.patch.multiple(
            GB, REPO=Path(td) / "repo", WINDOWS=True, gen_d3d12=replay, gen_vulkan_win32=replay,
            verify_layout_parity=mock.DEFAULT,
        ) as mocked:
            with self.assertRaisesRegex(GB.Refused, "win32"):
                GB.run_host(Path("unused"), Path(td), True, False)
            mocked["verify_layout_parity"].assert_called_once()
            self.assertFalse(GB.REPO.exists())


if __name__ == "__main__":
    unittest.main()
