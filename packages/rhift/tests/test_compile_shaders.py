"""Trust-boundary refusal tests for tools/compile-shaders.py."""
import copy
import hashlib
import importlib.util
import json
import struct
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("compile_shaders", REPO / "tools" / "compile-shaders.py")
CS = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(CS)


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _make_valid_dxil(digest_byte: int = 0x11) -> bytes:
    part = b"DXIL" + struct.pack("<I", 4) + b"\x00\x00\x00\x00"
    total_size = 32 + 4 + len(part)
    return b"DXBC" + bytes([digest_byte]) * 16 + struct.pack("<IIII", 1, total_size, 1, 36) + part


class TestShaderTrustBoundaries(unittest.TestCase):
    def test_refuses_unsigned_dxil(self):
        unsigned = b"DXBC" + bytes(16) + struct.pack("<IIII", 1, 48, 1, 36) + b"DXIL" + struct.pack("<I", 4) + bytes(4)
        with self.assertRaises(CS.Refused):
            CS.validate_dxil_blob(unsigned, "unsigned.dxil")

    def test_refuses_dxil_size_mismatch_and_truncated_parts(self):
        good = _make_valid_dxil()
        CS.validate_dxil_blob(good, "good.dxil")
        with self.assertRaises(CS.Refused):
            CS.validate_dxil_blob(good[:-1], "truncated.dxil")
        bad_parts = b"DXBC" + b"\x11" * 16 + struct.pack("<III", 1, 36, 99) + b"\x00\x00\x00\x00"
        with self.assertRaises(CS.Refused):
            CS.validate_dxil_blob(bad_parts, "bad_parts.dxil")

    def test_refuses_bad_dxil_magic(self):
        with self.assertRaises(CS.Refused):
            CS.validate_dxil_blob(b"NOPE" + b"\x01" * 32, "bad.dxil")

    def test_refuses_bad_spv_magic(self):
        blob = struct.pack("<5I", 0xDEADBEEF, 0x00010600, 0, 0, 0)
        with self.assertRaises(CS.Refused):
            CS.validate_spv_blob(blob, "bad.spv")

    def test_refuses_wrong_spv_version(self):
        blob = struct.pack("<5I", 0x07230203, 0x00010500, 0, 0, 0)
        with self.assertRaises(CS.Refused):
            CS.validate_spv_blob(blob, "v15.spv")

    def test_refuses_unaligned_spv(self):
        blob = struct.pack("<5I", 0x07230203, 0x00010600, 0, 0, 0) + b"\x00"
        with self.assertRaises(CS.Refused):
            CS.validate_spv_blob(blob, "unaligned.spv")

    def test_refuses_empty_lockfile(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "shaders.lock.json"
            p.write_text(json.dumps({"schema": 1, "files": {}}), encoding="utf-8")
            with self.assertRaises(CS.Refused):
                CS.verify_lock(p, REPO)

    def test_refuses_boolean_schema_and_tampered_blob(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            p_bool = root / "bool.lock.json"
            p_bool.write_text(json.dumps({"schema": True, "files": {}}), encoding="utf-8")
            with self.assertRaises(CS.Refused):
                CS.verify_lock(p_bool, root)

            # Build valid fake tree + lock, then tamper one byte of a blob.
            dxil = _make_valid_dxil(0x11)
            spv = struct.pack("<5I", 0x07230203, 0x00010600, 0, 0, 0)
            lock_files = {}
            for rel in CS.TRACKED_LOCK_FILES:
                if rel.endswith(".dxil"):
                    data = dxil
                elif rel.endswith(".spv"):
                    data = spv
                else:
                    data = f"// {rel}\n".encode("utf-8")
                fp = root / rel
                fp.parent.mkdir(parents=True, exist_ok=True)
                fp.write_bytes(data)
                lock_files[rel] = {"sha256": _sha(data), "bytes": len(data)}
            lock_path = root / "shaders" / "shaders.lock.json"
            lock_path.write_text(json.dumps({"schema": 1, "files": lock_files}), encoding="utf-8")
            CS.verify_lock(lock_path, root)  # baseline ok

            for rel in ("shaders/lit_shadow.slang", "shaders/src/gen_triangle.agni", "shaders/programs/src/lib.agni"):
                path = root / rel
                original = path.read_bytes()
                path.write_bytes(original + b" ")
                with self.assertRaisesRegex(CS.Refused, "hash/size mismatch"):
                    CS.verify_lock(lock_path, root)
                path.write_bytes(original)

            # Tamper same-size byte -> must fail hash check.
            (root / "shaders/out/triangle_vs.dxil").write_bytes(_make_valid_dxil(0x22))
            with self.assertRaises(CS.Refused):
                CS.verify_lock(lock_path, root)

    def test_read_capped_refuses_oversize(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "big.bin"
            p.write_bytes(b"A" * 17)
            self.assertEqual(CS.read_capped(p, 17, "exact"), b"A" * 17)
            with self.assertRaises(CS.Refused):
                CS.read_capped(p, 16, "too_big")

    def test_verify_and_snapshot_tools_refuses_tampered_and_extra_dll(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tc = root / "tc"
            snap = root / "snap"
            (tc / "slang-v1").mkdir(parents=True)
            (tc / "dxc-v1").mkdir(parents=True)
            (tc / "spirv_tools-v1").mkdir(parents=True)

            slang_b = b"slang-bin"
            dxc_b = b"dxc-bin"
            spv_b = b"spv-bin"
            (tc / "slang-v1" / "slangc.exe").write_bytes(slang_b)
            (tc / "dxc-v1" / "dxcompiler.dll").write_bytes(dxc_b)
            (tc / "spirv_tools-v1" / "spirv-val.exe").write_bytes(spv_b)

            deps = {
                "slang": {"version": "v1", "files": {"bin/slangc.exe": _sha(slang_b)}},
                "dxc": {"version": "v1", "files": {"bin/x64/dxcompiler.dll": _sha(dxc_b)}},
                "spirv_tools": {"version": "v1", "files": {"install/bin/spirv-val.exe": _sha(spv_b)}},
            }
            deps_path = root / "deps.json"
            deps_path.write_text(json.dumps(deps), encoding="utf-8")

            # Baseline succeeds and copies into snap.
            s_exe, d_dir, v_exe = CS.verify_and_snapshot_tools(tc, snap, deps_path)
            self.assertEqual(s_exe.read_bytes(), slang_b)
            self.assertEqual((d_dir / "dxcompiler.dll").read_bytes(), dxc_b)
            self.assertEqual(v_exe.read_bytes(), spv_b)

            # Side-loaded unexpected DLL must be refused.
            (tc / "dxc-v1" / "dxil.dll").write_bytes(b"evil")
            with self.assertRaises(CS.Refused):
                CS.verify_and_snapshot_tools(tc, root / "snap2", deps_path)
            (tc / "dxc-v1" / "dxil.dll").unlink()

            # Tampered pinned binary must be refused.
            (tc / "slang-v1" / "slangc.exe").write_bytes(b"tampered")
            with self.assertRaises(CS.Refused):
                CS.verify_and_snapshot_tools(tc, root / "snap3", deps_path)

    def test_reflection_codegen_refuses_malformed_and_conflicting(self):
        with self.assertRaises(CS.Refused):
            CS.generate_agni_reflection("bad-name!", "x.slang", [])
        with self.assertRaises(CS.Refused):
            CS.generate_agni_reflection("ok", "x.slang", [{"parameters": "not-a-list"}])
        # Conflicting binding slot across stages must be refused.
        d1 = {
            "parameters": [
                {
                    "name": "ubo",
                    "binding": {"kind": "descriptorTableSlot", "index": 0},
                    "type": {"kind": "constantBuffer"},
                }
            ]
        }
        d2 = {
            "parameters": [
                {
                    "name": "ubo",
                    "binding": {"kind": "descriptorTableSlot", "index": 2},
                    "type": {"kind": "constantBuffer"},
                }
            ]
        }
        with self.assertRaises(CS.Refused):
            CS.generate_agni_reflection("conflict", "c.slang", [d1, d2])
        # Valid minimal compute reflection generates deterministic Agni source.
        good_doc = {
            "parameters": [
                {
                    "name": "push",
                    "binding": {"kind": "pushConstantBuffer", "index": 0},
                    "type": {
                        "kind": "constantBuffer",
                        "elementType": {
                            "kind": "struct",
                            "name": "P",
                            "fields": [
                                {
                                    "name": "x",
                                    "type": {"kind": "scalar", "scalarType": "uint32"},
                                    "binding": {"kind": "uniform", "offset": 0, "size": 4},
                                }
                            ],
                        },
                    },
                }
            ],
            "entryPoints": [{"name": "cs_main", "stage": "compute", "threadGroupSize": [32, 1, 1]}],
        }
        out = CS.generate_agni_reflection("mini", "mini.slang", [good_doc]).decode("utf-8")
        self.assertIn("module gen_mini;", out)
        self.assertIn("pub const PUSH_CONSTANT_BYTES: u32 = 4;", out)
        self.assertIn("pub const WORKGROUP_SIZE_X: u32 = 32;", out)
        self.assertIn("pub c struct P {", out)

        # Newline injection in src_rel must be refused.
        with self.assertRaises(CS.Refused):
            CS.generate_agni_reflection("mini", "mini.slang\nexport C fn pwn() {}", [good_doc])
        # Boolean in threadGroupSize must be refused (Python bool is subclass of int).
        with self.assertRaises(CS.Refused):
            CS.generate_agni_reflection(
                "mini",
                "mini.slang",
                [{"parameters": [], "entryPoints": [{"name": "cs", "stage": "compute", "threadGroupSize": [True, 1, 1]}]}],
            )
        # Conflicting threadGroupSize across entry points must be refused.
        with self.assertRaises(CS.Refused):
            CS.generate_agni_reflection(
                "mini",
                "mini.slang",
                [
                    {
                        "parameters": [],
                        "entryPoints": [
                            {"name": "cs1", "stage": "compute", "threadGroupSize": [8, 1, 1]},
                            {"name": "cs2", "stage": "compute", "threadGroupSize": [16, 1, 1]},
                        ],
                    }
                ],
            )
        # Negative binding index or bool space must be refused.
        with self.assertRaises(CS.Refused):
            CS.generate_agni_reflection(
                "mini",
                "mini.slang",
                [{"parameters": [{"name": "u", "binding": {"kind": "descriptorTableSlot", "index": -1}, "type": {"kind": "constantBuffer"}}]}],
            )
        with self.assertRaises(CS.Refused):
            CS.generate_agni_reflection(
                "mini",
                "mini.slang",
                [{"parameters": [{"name": "u", "binding": {"kind": "descriptorTableSlot", "space": True, "index": 0}, "type": {"kind": "constantBuffer"}}]}],
            )
        # Non-dict field entry and overlapping/duplicate fields must be refused.
        with self.assertRaises(CS.Refused):
            CS.generate_agni_reflection(
                "mini",
                "mini.slang",
                [{"parameters": [{"name": "p", "binding": {"kind": "pushConstantBuffer"}, "type": {"kind": "constantBuffer", "elementType": {"kind": "struct", "name": "S", "fields": ["bad"]}}}]}],
            )
        with self.assertRaises(CS.Refused):
            CS.generate_agni_reflection(
                "mini",
                "mini.slang",
                [
                    {
                        "parameters": [
                            {
                                "name": "p",
                                "binding": {"kind": "pushConstantBuffer"},
                                "type": {
                                    "kind": "constantBuffer",
                                    "elementType": {
                                        "kind": "struct",
                                        "name": "S",
                                        "fields": [
                                            {"name": "a", "type": {"kind": "scalar", "scalarType": "uint32"}, "binding": {"offset": 0, "size": 4}},
                                            {"name": "b", "type": {"kind": "scalar", "scalarType": "uint32"}, "binding": {"offset": 2, "size": 4}},
                                        ],
                                    },
                                },
                            }
                        ]
                    }
                ],
            )


        self.assertEqual(
            CS._classify_binding_kind({"kind": "resource", "baseShape": "texture2D", "access": "readWrite"}),
            7,
        )
        self.assertEqual(
            CS._classify_binding_kind({"kind": "resource", "baseShape": "texture2D", "access": "read"}),
            2,
        )
        self.assertEqual(CS._classify_binding_kind({"kind": "samplerComparisonState"}), 3)


class TestTypedReflection(unittest.TestCase):
    def fixture(self):
        # Three 32-bit lanes occupy 12 bytes. Only the SPIR-V *aggregate*
        # rounds up to 16. Neither target reads the remaining four bytes.
        def stage(target, stage_name, entry):
            spv = target == "SPIRV"
            extent = 16 if spv else 12
            field = {
                "name": "color",
                "type": {"kind": "vector", "elementCount": 3,
                         "elementType": {"kind": "scalar", "scalarType": "float32"},
                         "sizes": [{"kind": "uniform", "value": 12, "alignment": 16 if spv else 4}]},
                "binding": {"kind": "uniform", "offset": 0, "size": 12, "elementStride": 4},
            }
            record = {
                "kind": "struct", "name": "Push", "fields": [field],
                "sizes": [{"kind": "uniform", "value": extent, "alignment": 16}],
            }
            binding = {"kind": "pushConstantBuffer" if spv else "constantBuffer", "index": 0}
            param = {
                "name": "push", "binding": binding,
                "type": {
                    "kind": "constantBuffer", "elementType": record,
                    "elementVarLayout": {"binding": {"kind": "uniform", "offset": 0, "size": extent, "elementStride": 0}},
                },
            }
            return {
                "parameters": [param],
                "entryPoints": [{"name": entry, "stage": stage_name, "parameters": [],
                                 "bindings": [{"name": "push", "binding": dict(binding, used=1)}]}],
            }
        return tuple([stage(target, "vertex", "vs_main"), stage(target, "fragment", "ps_main")]
                     for target in ("SPIRV", "DXIL"))

    def generate(self, vk, dx):
        return CS.generate_agni_reflection("triangle", "triangle.slang", vk, dx)

    def test_occupied_extent_and_static_guards(self):
        result = self.generate(*self.fixture())
        self.assertEqual(result, self.generate(*self.fixture()))
        for line in (
            b"PUSH_CONSTANT_BYTES: u32 = 12;", b"PUSH_SPIRV_EXTENT: usize = 16;",
            b"PUSH_DXIL_EXTENT: usize = 12;", b"PUSH_COLOR_DXIL_STRIDE: usize = 4;",
            b"pub c struct Push impl Copy, Plain", b"static_assert(memory::size_of<Push>()",
            b"static_assert(memory::offset_of<Push>(.color)",
        ):
            self.assertIn(line, result)

    def test_reject_incompatible_fields_on_either_target(self):
        for target in (0, 1):
            for change in ("bool", "pointer", "array", "vector", "stride", "gap", "overflow", "size", "offset", "type"):
                with self.subTest(target=target, change=change):
                    docs = self.fixture()
                    field = docs[target][0]["parameters"][0]["type"]["elementType"]["fields"][0]
                    if change in ("pointer", "array", "vector"):
                        field["type"]["elementType"]["kind"] = change
                    elif change in ("bool", "type"):
                        field["type"]["elementType"]["scalarType"] = "bool" if change == "bool" else "uint32"
                    else:
                        key, value = {"stride": ("elementStride", 8), "gap": ("offset", 16),
                                      "offset": ("offset", 2), "size": ("size", 16),
                                      "overflow": ("offset", 1 << 32)}[change]
                        field["binding"][key] = value
                    with self.assertRaisesRegex(CS.Refused, "triangle vertex vs_main: .*color"):
                        self.generate(*docs)

    def test_reject_unexplained_tail_and_mismatched_entries(self):
        for change in ("tail", "register", "double", "entry", "target", "identity"):
            with self.subTest(change=change):
                vk, dx = self.fixture()
                block = dx[0]["parameters"][0]
                if change == "tail":
                    block["type"]["elementVarLayout"]["binding"]["size"] = 16
                    block["type"]["elementType"]["sizes"][0]["value"] = 16
                elif change == "register":
                    block["binding"]["space"] = 1
                elif change == "double":
                    for stage in (vk[0], dx[0]):
                        stage["parameters"].append(dict(stage["parameters"][0], name="second"))
                elif change == "entry":
                    dx[0]["entryPoints"][0]["name"] = "other_vs"
                elif change == "identity":
                    for stage in (vk[0], dx[0]):
                        stage["parameters"][0]["type"]["elementType"]["name"] = "Different"
                else:
                    dx.pop()
                with self.assertRaisesRegex(CS.Refused, "triangle"):
                    self.generate(vk, dx)


    def lit_fixture(self):
        vk, dx = self.fixture()
        for target, pair in (("SPIRV", vk), ("DXIL", dx)):
            pair.insert(0, copy.deepcopy(pair[0]))
            pair[0]["entryPoints"][0]["name"] = "shadow_vs"
            for index, doc in enumerate(pair):
                ep = doc["entryPoints"][0]
                if ep["stage"] == "vertex":
                    ep["parameters"] = [{
                        "name": "input", "binding": {"kind": "varyingInput", "index": 0},
                        "type": {"kind": "struct", "fields": [{
                            "name": "pos", "semanticName": "TEXCOORD",
                            "binding": {"kind": "varyingInput", "index": 0},
                            "type": {"kind": "vector", "elementCount": 3,
                                     "elementType": {"kind": "scalar", "scalarType": "float32"}},
                        }]},
                    }]
                for slot, name in enumerate(("material", "map")):
                    b = {"kind": "descriptorTableSlot", "index": slot}
                    if target == "DXIL":
                        b.update(kind="shaderResource", space=1)
                    doc["parameters"].append({
                        "name": name, "binding": b,
                        "type": {"kind": "resource", "baseShape": "texture2D",
                                 "sizes": [{"kind": b["kind"], "value": 1}]},
                    })
                    ep["bindings"].append({"name": name, "binding": dict(b, used=int(index == 2))})
        return vk, dx

    def lit(self, vk, dx):
        return CS.generate_agni_reflection("lit_shadow", "lit_shadow.slang", vk, dx)

    def test_separate_programs_and_changed_input(self):
        vk, dx = self.lit_fixture()
        original = self.lit(vk, dx)
        self.assertIn(b'DEPTH_VS_ENTRY: StringView = "shadow_vs"', original)
        self.assertIn(b"DEPTH_BINDING_COUNT: u32 = 0", original)
        self.assertNotIn(b"DEPTH_PS_ENTRY", original)
        self.assertNotIn(b"DEPTH_BINDING_MAP", original)
        self.assertIn(b"GRAPHICS_BINDING_MAP_FRAGMENT: bool = true", original)
        self.assertIn(b"binding_map_kind(): BindingKind { return BindingKind.sampled_texture;", original)
        self.assertIn(b"BINDING_MAP_KIND: u32 = 2", original)
        self.assertIn(b"GRAPHICS_INPUT_POS_FLOAT32_COMPONENTS: u32 = 3", original)
        for pair in (vk, dx):
            vertex = pair[1]["entryPoints"][0]["parameters"][0]["type"]["fields"][0]
            vertex["type"]["elementCount"] = 2
            for doc in pair:
                doc["parameters"][2]["binding"]["index"] = 3
                doc["entryPoints"][0]["bindings"][2]["binding"]["index"] = 3
                doc["parameters"][0]["type"]["elementType"]["fields"][0]["name"] = "tint"
        changed = self.lit(vk, dx)
        self.assertIn(b"GRAPHICS_INPUT_POS_FLOAT32_COMPONENTS: u32 = 2", changed)
        self.assertIn(b"BINDING_MAP_SLOT: u32 = 3", changed)
        self.assertIn(b"PUSH_TINT_OFFSET", changed)
        self.assertNotEqual(original, changed)

    def test_program_rejects_ambiguous_stage_inputs_and_bindings(self):
        for case in ("conflict", "location", "width", "used", "count", "slot", "space", "resource",
                     "stage", "name", "unknown", "push"):
            with self.subTest(case=case):
                vk, dx = self.lit_fixture()
                doc = dx[1]
                ep = doc["entryPoints"][0]
                param = doc["parameters"][2]
                usage = ep["bindings"][2]["binding"]
                field = ep["parameters"][0]["type"]["fields"][0]
                if case == "conflict":
                    for pair in (vk, dx):
                        pair[1]["parameters"][2]["binding"]["index"] = 0
                        pair[1]["entryPoints"][0]["bindings"][2]["binding"]["index"] = 0
                elif case == "location":
                    field["binding"]["index"] = 2
                elif case == "width":
                    field["type"]["elementCount"] = 2
                elif case == "used":
                    usage["used"] = 1
                elif case == "count":
                    param["type"]["sizes"][0]["value"] = 2
                elif case == "slot":
                    usage["index"] = 4
                elif case == "space":
                    usage["space"] = param["binding"]["space"] = 2
                elif case == "resource":
                    param["type"]["baseShape"] = "texture3D"
                elif case == "stage":
                    ep["stage"] = "fragment"
                elif case == "name":
                    doc["parameters"][0]["type"]["elementType"]["fields"][0]["name"] = "tint"
                elif case == "unknown":
                    ep["bindings"].pop()
                else:
                    ep["bindings"][0]["binding"]["index"] = 7
                with self.assertRaisesRegex(CS.Refused, "lit_shadow vertex vs_main:"):
                    self.lit(vk, dx)

    def test_sparse_vertex_locations_follow_semantics_not_dx_registers(self):
        vk, dx = self.lit_fixture()
        param = vk[1]["entryPoints"][0]["parameters"][0]
        param["binding"]["count"] = 4
        param["type"]["fields"][0]["binding"]["index"] = 3
        dx_param = dx[1]["entryPoints"][0]["parameters"][0]
        dx_param["type"]["fields"][0]["semanticIndex"] = 3
        self.assertIn(b"GRAPHICS_INPUT_POS_LOCATION: u32 = 3;", self.lit(vk, dx))
        dx_param["type"]["fields"][0]["semanticIndex"] = 2
        with self.assertRaisesRegex(CS.Refused, "vertex attributes differ"):
            self.lit(vk, dx)

    def test_push_limit_applies_to_occupied_range_only(self):
        _, dx = self.fixture()
        block = dx[0]["parameters"][0]
        t = block["type"]
        record = t["elementType"]
        item = record["fields"][0]
        for count in (32, 33):
            record["fields"] = [
                dict(item, name=f"value{i}", binding=dict(item["binding"], offset=i * 4, size=4, elementStride=0),
                     type={"kind": "scalar", "scalarType": "float32",
                           "sizes": [{"kind": "uniform", "value": 4, "alignment": 4}]})
                for i in range(count)
            ]
            record["sizes"][0]["value"] = t["elementVarLayout"]["binding"]["size"] = count * 4
            if count == 32:
                self.assertEqual(CS._record_layout(block, "DXIL", True)[2][0], 128)
            else:
                with self.assertRaisesRegex(CS.Refused, "128-byte limit"):
                    CS._record_layout(block, "DXIL", True)

    def test_neutral_binding_tags_track_rhift(self):
        # Agni's BindingKind.eq and the native backends depend on this order.
        pipeline = (REPO / "src/types/pipeline.agni").read_text(encoding="utf-8")
        body = pipeline.split("pub enum BindingKind ", 1)[1].split("{", 1)[1].split("}", 1)[0]
        names = tuple(name.strip() for name in body.split(",") if name.strip())
        self.assertEqual(names, CS.BINDING_KINDS)
        compute = (REPO / "shaders/src/gen_compute_fill.agni").read_text(encoding="utf-8")
        for value, name in enumerate(names):
            self.assertIn(f"    {name} = {value},", compute)

    def test_format_presets_only_for_color_programs(self):
        source = CS.generate_program_adapters().decode()
        self.assertIn("pub fn triangle_for(color_format: Format): GraphicsPipelineDesc", source)
        self.assertIn("pub fn lit_shadow_for(color_format: Format, bindings:", source)
        self.assertEqual(source.count("color_format: color_format,"), 2)
        self.assertNotIn("compute_fill_for(", source)
        self.assertNotIn("lit_shadow_depth_for(", source)

    def test_companion_and_all_target_outputs_are_locked(self):
        self.assertIn("shaders/programs/src/lib.agni", CS.TRACKED_LOCK_FILES)
        self.assertEqual(CS.generate_program_adapters(), (REPO / "shaders/programs/src/lib.agni").read_bytes())
        for _, variants in CS.VARIANTS.items():
            for stages in variants.values():
                for stage in stages:
                    for suffix in ("dxil", "spv"):
                        self.assertIn(f"shaders/out/{stage}.{suffix}", CS.TRACKED_LOCK_FILES)


if __name__ == "__main__":
    unittest.main()
