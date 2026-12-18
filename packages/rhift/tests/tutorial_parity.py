"""Compare complete tutorials at Null's HAL boundary in throwaway package trees.

Run with python -I tests/tutorial_parity.py. Pass --out DIR to keep the logs
and JSON traces. Scratch package trees are always removed. Never use the
instrumented programs for timings. Each program creates a fresh Null instance,
so its deterministic (slot, generation) pairs are creation-order identities.
"""
import argparse
import difflib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures/tutorials"


def event(name, fields=""):
    args = "".join(" {" + field + "}" for field in fields.split())
    return f'discard io::println($"RHIFT|{name}{args}");'


def each(array, line):
    return f"for (var i: usize = 0; i < {array}.len(); i += 1) {{ {line} }}"


def tag(src, name, expr):
    # Match by variant name, without relying on tag representation or padding.
    body = re.search(r"pub enum " + name + r"\b[^{]*\{([^}]+)\}", src)[1]
    cases = re.findall(r"^\s*(\w+)\s*(?:=\s*\d+)?\s*,", body, re.M)
    if not cases:
        raise ValueError(f"No variants for {name}")
    arms = " ".join(f'.{c} => "{c}",' for c in cases)
    return f"match {expr} {{ {arms} }}"


def instrument(package):
    path = package / "src/hal/null_backend.agni"
    source = path.read_text(encoding="utf-8")
    types = "\n".join(p.read_text(encoding="utf-8") for p in (package / "src/types").glob("*.agni"))
    fields = {
        "cmd_begin": "", "cmd_abandon": "", "cmd_fault": "",
        "create_buffer": "desc.size desc.usage.raw()",
        "create_texture": "desc.width desc.height desc.depth_or_layers desc.mip_levels desc.sample_count desc.format.to_u32() desc.usage.raw()",
        "create_texture_view": "tex_slot tex_gen desc.base_mip desc.mip_count desc.base_layer desc.layer_count desc.format.to_u32()",
        "create_graphics_pipeline": "desc.vs_entry desc.ps_entry desc.vs_dxil.len() desc.ps_dxil.len() desc.vs_spirv.len() desc.ps_spirv.len() desc.color_format.to_u32() desc.sample_count desc.push_constant_bytes desc.vertex_bindings.len() desc.vertex_attributes.len() desc.bind_groups.count",
        "create_compute_pipeline": "desc.cs_entry desc.cs_dxil.len() desc.cs_spirv.len() desc.push_constant_bytes desc.bind_groups.count",
        "create_bind_group_layout": "desc.entries.len()",
        "create_bind_group": "desc.layout.slot desc.layout.generation desc.entries.len()",
        "write_buffer": "slot generation offset data.len()",
        "cmd_barriers": "tex_barriers.len() buf_barriers.len()",
        "cmd_copy_buffer": "src_slot src_gen src_offset dst_slot dst_gen dst_offset size",
        "cmd_copy_texture_to_buffer": "tex_slot tex_gen buf_slot buf_gen src_sub.mip_level src_sub.array_layer src_sub.x src_sub.y src_sub.z width height depth row_pitch slice_pitch buffer_offset",
        "cmd_copy_buffer_to_texture": "buf_slot buf_gen tex_slot tex_gen dst_sub.mip_level dst_sub.array_layer dst_sub.x dst_sub.y dst_sub.z width height depth row_pitch slice_pitch buffer_offset",
        "cmd_begin_render_pass": "desc.width desc.height desc.layer_count desc.colors.len()",
        "cmd_end_render_pass": "",
        "cmd_set_viewport": "vp.x vp.y vp.width vp.height vp.min_depth vp.max_depth",
        "cmd_set_scissor": "sc.x sc.y sc.width sc.height",
        "cmd_set_graphics_pipeline": "slot generation",
        "cmd_set_compute_pipeline": "slot generation",
        "cmd_set_push_constants": "offset data.len()",
        "cmd_set_compute_push_constants": "offset data.len()",
        "cmd_draw": "args.vertex_count args.instance_count args.first_vertex args.first_instance",
        "cmd_dispatch": "x y z",
        "device_wait_serial": "sub.queue.repr() sub.serial.repr() timeout_ns",
        "device_wait_idle": "",
        "queue_signal": "queue_index",
        "queue_wait_for": "queue_index wait_on.queue.repr() wait_on.serial.repr()",
        "queue_submit": "queue_index",
        "queue_submit_batch": "queue_index lists.len()",
        "swapchain_present": "image_index dirty_rects.len()",
        "swapchain_submit_present": "image_index dirty_rects.len()",
        "swapchain_skip": "image_index",
    }
    for stage in ("graphics", "compute"):
        key = f"cmd_set_{stage}_bind_group"
        fields[key] = "set slot generation"
        fields[key + "_dynamic"] = "set slot generation offsets.len()"
    for name, args in fields.items():
        pattern = r"pub unsafe fn Null\." + name + r"\([^)]*\)[^{]*\{"
        locations = list(re.finditer(pattern, source))
        if len(locations) != 1:
            raise ValueError(f"Null.{name} changed")
        code = event(name, args)
        if "queue_index" in args:
            code = "var queue_index: u32 = 0; unsafe { queue_index = Null.queue_id(q).repr(); }\n" + code
        if "data.len()" in args:
            code += each("data", event("byte", "data[i]"))
        if "offsets.len()" in args:
            code += each("offsets", event("offset", "offsets[i]"))
        if name == "cmd_barriers":
            for array, resource in (("tex_barriers", "texture"), ("buf_barriers", "buffer")):
                values = f"b.{resource}.slot b.{resource}.generation before after"
                if resource == "texture":
                    values += " b.range.base_mip b.range.mip_count b.range.base_layer b.range.layer_count"
                code += each(array, f"let b = {array}[i]; let before = " +
                             tag(types, "ResourceState", "b.before") + "; let after = " +
                             tag(types, "ResourceState", "b.after") + "; " + event(resource, values))
        if name == "cmd_begin_render_pass":
            code += each("desc.colors", "let c = desc.colors[i]; let load = " +
                         tag(types, "LoadOp", "c.load") + "; let store = " +
                         tag(types, "StoreOp", "c.store") + "; " +
                         event("attachment", "c.view.slot c.view.generation load store c.clear_color[0] c.clear_color[1] c.clear_color[2] c.clear_color[3]"))
        if name == "create_bind_group_layout":
            code += each("desc.entries", "let e = desc.entries[i]; let kind = " +
                         tag(types, "BindingKind", "e.kind") + "; " +
                         event("binding", "e.binding kind e.stages.raw()"))
        if name == "create_bind_group":
            code += each("desc.entries", "let e = desc.entries[i]; match e.resource { " +
                         ".buffer { key, offset, size } => { " +
                         event("buffer_entry", "e.binding key.slot key.generation offset size") +
                         ' }, _ => { ' + event("unexpected_binding") + ' }, }')
        for field, kind in {"create_buffer": [("memory", "MemoryUsage")],
                            "create_graphics_pipeline": [("cull", "CullMode"), ("front_face", "FrontFace"),
                                                         ("topology", "Topology")]}.get(name, []):
            code += f"let {field} = " + tag(types, kind, "desc." + field) + "; " + event(field, field)
        pos = locations[0].end()
        source = source[:pos] + "\n    " + code + "\n" + source[pos:]
    path.write_text(source, encoding="utf-8")


def collect(output):
    traces = {}
    events = []
    for line in output.splitlines():
        if line.startswith("RHIFT|"):
            value = line.split("|", 1)[1]
            if not value.strip():
                raise ValueError("Empty trace event")
            if value.startswith("byte "):
                if not events or events[-1][0] not in PAYLOAD:
                    raise ValueError("Orphan payload byte")
                parts = value.split()
                if len(parts) != 2 or not 0 <= int(parts[1]) <= 255:
                    raise ValueError(f"Invalid payload byte: {value}")
                events[-1][-1].append(int(parts[1]))
            else:
                row = value.split()
                if row[0] in PAYLOAD:
                    row.append([])
                events.append(row)
        if line.startswith("[tutorial ") and "] Null:" in line and " PASS" in line:
            case = line[10:12]
            if not events or case in traces:
                raise ValueError(f"Missing or duplicate trace for {case}")
            traces[case], events = events, []
    if events or set(traces) != {"01", "02", "03"}:
        raise ValueError("Truncated or missing Null trace")
    for case, rows in traces.items():
        for row in rows:
            if row[0] in PAYLOAD and len(row[-1]) != int(row[-2]):
                raise ValueError(f"Truncated {case} {row[0]}")
            if row[0] in ("cmd_fault", "unexpected_binding"):
                raise ValueError(f"Unexpected {case} {row}")
        # Device.close drains once after cleanup. No wait may migrate into recording.
        if [i for i, r in enumerate(rows) if r[0] == "device_wait_idle"] != [len(rows) - 1]:
            raise ValueError(f"{case} expected only the final close drain")
        submits = [r for r in rows if r[0].startswith("queue_submit")]
        if len(submits) != (3 if case == "03" else 1):
            raise ValueError(f"{case} submission count changed")
        pushes = [r for r in rows if r[0] in PAYLOAD and r[0] != "write_buffer"]
        push_kind = "cmd_set_compute_push_constants" if case == "02" else "cmd_set_push_constants"
        if any(row[0] != push_kind for row in pushes):
            raise ValueError(f"{case} push stage changed")
        if case == "02":
            if [r[1:] for r in rows if r[0] == "binding"] != [
                ["0", "uniform_buffer", "4"], ["1", "storage_buffer", "4"],
            ]:
                raise ValueError("Compute binding layout changed")
            expected = struct.pack("<II", 256, 7)
            if [r[1:] for r in rows if r[0] == "cmd_dispatch"] != [["4", "1", "1"]]:
                raise ValueError("Dispatch size changed")
            writes = [bytes(r[-1]) for r in rows if r[0] == "write_buffer"]
            if writes != [struct.pack("<256I", *(i * 5 + 1 for i in range(256))), b"\x03" + bytes(255)]:
                raise ValueError("Compute input or uniform bytes changed")
        else:
            draws = [r[1:] for r in rows if r[0] == "cmd_draw"]
            if draws != [["3", "1", "0", "0"]] * (2 if case == "03" else 1):
                raise ValueError(f"{case} draw geometry changed")
            if case == "03":
                writes = [bytes(r[-1]) for r in rows if r[0] == "write_buffer"]
                if writes != [bytes((i * 7 + 3) & 255 for i in range(64))]:
                    raise ValueError("FrameGraph upload seed changed")
            color = (1, 0, 0, 1) if case == "01" else (0, 1, 0, 1)
            expected = struct.pack("<10f", *color, -.75, .75, .75, .75, 0, -.75)
        if len(pushes) != (2 if case == "03" else 1) or any(
                row[1] != "0" or bytes(row[-1]) != expected for row in pushes):
            raise ValueError(f"{case} push payload or count changed")
    return traces


PAYLOAD = {"write_buffer", "cmd_set_push_constants", "cmd_set_compute_push_constants"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agni", default=os.environ.get("AGNI_BIN") or os.environ.get("AGNI") or "agni")
    parser.add_argument("--out", type=Path, help="Keep both logs and JSON traces in DIR")
    args = parser.parse_args()
    agni = shutil.which(args.agni)
    if not agni:
        parser.error("Set AGNI_BIN or supply --agni")
    agni = str(Path(agni).absolute())  # Subprocess cwd is the scratch project.
    results = []
    with tempfile.TemporaryDirectory(prefix="rhift-proof-") as tmp:
        root = Path(tmp)
        out = args.out.resolve() if args.out else root
        out.mkdir(parents=True, exist_ok=True)
        ignore = shutil.ignore_patterns(".agni", ".crux", ".git", ".local", "build", "target", "__pycache__")
        for folder in ("jobs", "rhift"):
            shutil.copytree(ROOT.parent / folder, root / folder, ignore=ignore)
        package = root / "rhift"
        instrument(package)
        suite = package / "samples/tutorials"
        for path in (suite / "tests").glob("*.agni"):
            path.unlink()
        for label in ("explicit", "typed"):
            for f in sorted(FIXTURES.glob("*.agni.in")):
                dest = suite / "tests" / f.stem
                origin = f if label == "explicit" else ROOT / "samples/tutorials/tests" / f.stem
                # Native results are exercised by the unmodified tutorial suite.
                # Only instantiate the Null path in this separate recording build.
                body = origin.read_text(encoding="utf-8")
                marker = "    match run_d3d12()"
                if body.count(marker) != 1:
                    raise ValueError(f"Unknown tutorial entry point in {origin}")
                dest.write_text(body.split(marker)[0] + "    return 0;\n}\n", encoding="utf-8")
            cmd = [agni, "test", "--locked", "--offline", "--release", "--manifest-path", "agni.toml"]
            log = out / f"{label}.log"
            with log.open("wb") as stream:
                result = subprocess.run(cmd, cwd=suite, stdout=stream, stderr=subprocess.STDOUT)
            if result.returncode:
                if args.out:
                    raise SystemExit(f"{label} failed, see {log}")
                tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-25:]
                raise SystemExit(f"{label} failed ({result.returncode})\n" + "\n".join(tail))
            traces = collect(log.read_text(encoding="utf-8"))
            text = json.dumps(traces, indent=2)
            (out / f"{label}.json").write_text(text + "\n", encoding="utf-8")
            results.append(text.splitlines())
    if results[0] != results[1]:
        raise SystemExit("\n".join(difflib.unified_diff(*results, fromfile="explicit", tofile="typed")))
    print("Matching triangle, compute and graph traces with exact push and buffer payloads")


if __name__ == "__main__":
    main()
