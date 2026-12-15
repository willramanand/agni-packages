"""Unit and trust-boundary refusal tests for tools/gen-bindings.py."""
import importlib.util
import json
import sys
import tempfile
import unittest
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
pub struct ID3D12Device impl unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12CommandQueue impl unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12CommandAllocator impl unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12GraphicsCommandList impl unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12Fence impl unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12Resource impl unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12DescriptorHeap impl unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12RootSignature impl unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12PipelineState impl unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12Debug impl unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12InfoQueue impl unsafe com::Interface { lpVtbl: const void*; }
pub struct IDXGIFactory4 impl unsafe com::Interface { lpVtbl: const void*; }
pub struct IDXGIAdapter1 impl unsafe com::Interface { lpVtbl: const void*; }
pub struct IDXGISwapChain3 impl unsafe com::Interface { lpVtbl: const void*; }
pub fn ID3D12Device.CreateCommandList(
    self: &ID3D12Device,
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
pub struct ID3D12Device impl unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12CommandQueue impl unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12CommandAllocator impl unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12GraphicsCommandList impl unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12Fence impl unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12Resource impl unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12DescriptorHeap impl unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12RootSignature impl unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12PipelineState impl unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12Debug impl unsafe com::Interface { lpVtbl: const void*; }
pub struct ID3D12InfoQueue impl unsafe com::Interface { lpVtbl: const void*; }
pub struct IDXGIFactory4 impl unsafe com::Interface { lpVtbl: const void*; }
pub struct IDXGIAdapter1 impl unsafe com::Interface { lpVtbl: const void*; }
pub struct IDXGISwapChain3 impl unsafe com::Interface { lpVtbl: const void*; }
pub c struct D3D12_VERTEX_BUFFER_VIEW { BufferLocation: D3D12_GPU_VIRTUAL_ADDRESS; }
pub fn ID3D12GraphicsCommandList.IASetVertexBuffers(self: &ID3D12GraphicsCommandList, v: &D3D12_VERTEX_BUFFER_VIEW) {}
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
            p.write_text(json.dumps({"schema": 1, "files": {}}), encoding="utf-8")
            with self.assertRaises(GB.Refused):
                GB.verify_lock_hashes(p, REPO)


if __name__ == "__main__":
    unittest.main()
