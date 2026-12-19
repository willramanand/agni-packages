"""Replay the R09/R10 fixture on two package checkouts using the Null backend.

python -I tests/veyl_upload_parity.py --base OLD_REPO --candidate NEW_REPO --out DIR
Each repository contains packages/{jobs,rhift,veyl}. Use a fresh output directory.
Only private copies acquire a test overlay. Never time these programs.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import tempfile
import tomllib

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixtures/veyl_upload.agni.in"
FIELDS = {
    "cmd_begin": "", "cmd_fault": "", "cmd_abandon": "",
    "cmd_barriers": "tex_barriers.len() buf_barriers.len()",
    "cmd_copy_buffer_to_texture": (
        "buf_slot buf_gen tex_slot tex_gen dst_sub.mip_level dst_sub.array_layer "
        "dst_sub.x dst_sub.y dst_sub.z width height depth row_pitch slice_pitch buffer_offset"
    ),
    "create_texture": "desc.width desc.height desc.format.to_u32() desc.usage.raw()",
    "create_texture_view": "tex_slot tex_gen desc.format.to_u32()",
    "create_buffer": "desc.size desc.usage.raw()",
    "map_buffer": "slot generation",
    "write_buffer": "slot generation offset data.len()",
    "flush_buffer": "slot generation offset size",
    "queue_submit": "queue_index",
    "queue_submit_batch": "lists.len()",
    "destroy_buffer": "slot generation",
    "destroy_texture": "slot generation",
    "destroy_texture_view": "slot generation",
}
PAYLOAD = """
    // Test-only Null software backing as consumed by the backend.
    unsafe {
        let st = (*cl.ptr).shared.get();
        var g = st.store.lock();
        let store = g.get_mut();
        assert(store.buffers[buf_slot as usize].alive);
        assert(store.buffers[buf_slot as usize].generation == buf_gen);
        assert(store.textures[tex_slot as usize].alive);
        assert(store.textures[tex_slot as usize].generation == tex_gen);
        let format = store.textures[tex_slot as usize].format;
        let rows = format.row_count(height);
        let row = format.row_bytes(width);
        discard io::println($"RHIFT|payload {rows} {row}");
        for (var y: u64 = 0; y < rows; y += 1) {
            for (var x: u64 = 0; x < row; x += 1) {
                let index = (buffer_offset + y * (row_pitch as u64) + x) as usize;
                let byte = store.buffers[buf_slot as usize].data[index];
                discard io::println($"RHIFT|byte {byte}");
            }
        }
    }
"""


def instrument(root):
    helpers = runpy.run_path(str(HERE / "tutorial_parity.py"))
    event, each, tag = (helpers[k] for k in ("event", "each", "tag"))
    types = "\n".join(p.read_text(encoding="utf-8") for p in (root / "src/types").glob("*.agni"))
    path = root / "src/hal/null_backend.agni"
    source = path.read_text(encoding="utf-8")
    for fn, args in FIELDS.items():
        pattern = r"pub unsafe fn Null\." + fn + r"\([^)]*\)[^{]*\{"
        matches = list(re.finditer(pattern, source))
        if len(matches) != 1:
            raise ValueError(f"Expected one Null.{fn} implementation")
        pos = matches[0].end()
        code = event(fn, args)
        if fn == "cmd_barriers":
            code += each("tex_barriers", "let b = tex_barriers[i]; let before = " +
                         tag(types, "ResourceState", "b.before") + "; let after = " +
                         tag(types, "ResourceState", "b.after") + "; " +
                         event("transition", "b.texture.slot b.texture.generation before after "
                               "b.range.base_mip b.range.mip_count b.range.base_layer b.range.layer_count"))
        if fn == "queue_submit":
            code = "var queue_index: u32 = 0; unsafe { queue_index = Null.queue_id(q).repr(); }\n" + code
        if fn == "create_buffer":
            code += "let usage = " + tag(types, "MemoryUsage", "desc.memory") + "; " + event("memory", "usage")
        if fn == "cmd_copy_buffer_to_texture":
            code += PAYLOAD
        source = source[:pos] + "\n    " + code + "\n" + source[pos:]
    path.write_bytes(source.encode())


def run(repo, tool, work, fixture=FIXTURE, overlay=instrument):
    packages = work / "packages"
    ignore = shutil.ignore_patterns(".agni", ".git", ".local", "target", "__pycache__")
    for pkg in ("jobs", "rhift", "veyl"):
        shutil.copytree(repo / "packages" / pkg, packages / pkg, ignore=ignore)
    overlay(packages / "rhift")
    app = work / "caller"
    (app / "src").mkdir(parents=True)
    shutil.copyfile(fixture, app / "src/main.agni")

    def version(name):
        return tomllib.loads((packages / name / "agni.toml").read_text(encoding="utf-8"))["package"]["version"]

    (app / "agni.toml").write_text(f"""[package]
name = "upload_trace"
version = "0.1.0"
entry = "src/main.agni"

[dependencies]
rhift = {{ path = "../packages/rhift", version = "{version("rhift")}" }}
veyl = {{ path = "../packages/veyl", version = "{version("veyl")}" }}
""", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AGNI_", "CRUX_"))}
    env.update(AGNI_DAEMON="off", AGNI_PACKAGES_DIR=str(packages))
    for key in ("AGNI_HOME", "AGNI_PARTITION_CACHE", "AGNI_STD_CACHE", "TMP", "TEMP"):
        (work / key).mkdir()
        env[key] = str(work / key)
    proc = subprocess.run([tool, "run", "--offline", "-j", "1"], cwd=app, env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8",
                          creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
    if proc.returncode:
        raise RuntimeError(f"{repo} exited {proc.returncode}\n{proc.stdout[-2500:]}")
    return proc.stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agni", default=os.environ.get("AGNI_BIN", "agni"))
    for key in ("base", "candidate", "out"):
        parser.add_argument("--" + key, required=True, type=Path)
    args = parser.parse_args()
    tool = shutil.which(args.agni)
    if not tool:
        parser.error("Set AGNI_BIN or supply --agni")
    tool = Path(tool).resolve()
    compare = runpy.run_path(str(HERE / "veyl_upload_compare.py"))["compare"]
    args.out.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="rhift-uploads-") as tmp:
        root = Path(tmp)
        base = run(args.base.resolve(), tool, root / "base")
        candidate = run(args.candidate.resolve(), tool, root / "candidate")
        result = compare(base, candidate)
    result["tool_sha256"] = hashlib.sha256(tool.read_bytes()).hexdigest()
    result["fixture_sha256"] = hashlib.sha256(FIXTURE.read_bytes()).hexdigest()
    (args.out / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("R09/R10 passed", result["sha256"])


if __name__ == "__main__":
    main()
