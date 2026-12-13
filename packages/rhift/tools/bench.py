#!/usr/bin/env python3
"""Rhift performance and S3 monomorphization benchmark harness.

Measures:
  1. CPU hot-path recording overhead (`RenderPass.draw` vs raw `Backend.cmd_draw`
     twin) in `--release` (with Crux runtime checks enabled) across Null, Vulkan 1.3,
     and (on Windows) D3D12.
  2. S3 monomorphization cost (`rhift-design.md` §6 S3): clean `--release` compile
     time and binary size for a realistic generic renderer instantiated for 1 backend
     (`Vulkan`) vs all platform backends (`Null` + `Vulkan` [+ `D3d12` on Windows]).
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def default_crux_bin() -> Path:
    if platform.system() == "Windows":
        env = os.environ.get("CRUX_BIN")
        if env:
            return Path(env)
        return Path("C:/repos/cairn/.claude/worktrees/rhift-cc/build-release/crux.exe")
    env = os.environ.get("CRUX_LINUX_BIN")
    if env:
        return Path(env)
    return Path("/mnt/c/repos/cairn/.claude/worktrees/rhift-cc/build-linux-release/crux")


def toml_path(p: Path) -> str:
    return p.resolve().as_posix().replace("\\", "\\\\").replace('"', '\\"')


CPU_BENCH_MAIN = r'''
module main;

import rhift;
import rhift::AdapterKind;
import rhift::Backend;
import rhift::BlendState;
import rhift::ColorAttachment;
import rhift::ColorTargets;
import rhift::CommandList;
import rhift::CullMode;
import rhift::DebugLevel;
import rhift::DepthStencilState;
import rhift::DeviceDesc;
import rhift::DrawArgs;
import rhift::Format;
import rhift::FrontFace;
import rhift::GpuError;
import rhift::GraphicsPipelineDesc;
import rhift::Instance;
import rhift::InstanceDesc;
import rhift::LoadOp;
import rhift::MultiRenderPassDesc;
import rhift::Null;
import rhift::PipelineBindGroups;
import rhift::QueueKind;
import rhift::RasterState;
import rhift::RenderPassDesc;
import rhift::ResourceState;
import rhift::Scissor;
import rhift::StencilState;
import rhift::StoreOp;
import rhift::SubresourceTextureBarrier;
import rhift::TextureDesc;
import rhift::TextureSubresourceRange;
import rhift::TextureUsage;
import rhift::TextureViewDesc;
import rhift::Topology;
import rhift::VertexAttribute;
import rhift::VertexBinding;
import rhift::Viewport;
import rhift::Vulkan;
import rhift_shaders;
import rhift_shaders::gen_triangle;
import std::flags::Flags;
import std::io;
import std::string::StringView;

@target::os("windows")
import rhift::D3d12;

@target::os("windows")
extern C fn QueryPerformanceCounter(lpPerformanceCount: i64*): i32;

@target::os("windows")
extern C fn QueryPerformanceFrequency(lpFrequency: i64*): i32;

@target::os("windows")
fn monotonic_ns(): u64 {
    var cnt: i64 = 0;
    var freq: i64 = 1;
    unsafe {
        discard QueryPerformanceCounter(&raw mut cnt);
        discard QueryPerformanceFrequency(&raw mut freq);
    }
    if (cnt <= 0 || freq <= 0) {
        return 0;
    }
    let c = cnt as u64;
    let f = freq as u64;
    let sec = c / f;
    let rem = c % f;
    return sec * 1000000000 + (rem * 1000000000) / f;
}

@target::os("linux")
c struct Timespec {
    tv_sec: i64;
    tv_nsec: i64;
}

@target::os("linux")
extern C fn clock_gettime(clk_id: i32, tp: Timespec*): i32;

@target::os("linux")
fn monotonic_ns(): u64 {
    var ts = Timespec { tv_sec: 0, tv_nsec: 0 };
    unsafe {
        discard clock_gettime(1, &raw mut ts);
    }
    if (ts.tv_sec < 0 || ts.tv_nsec < 0) {
        return 0;
    }
    return (ts.tv_sec as u64) * 1000000000 + (ts.tv_nsec as u64);
}

fn sort_u64_5(a: &mut u64[5]) {
    var i: usize = 0;
    while (i < 5) {
        var j: usize = i + 1;
        while (j < 5) {
            if ((*a)[j] < (*a)[i]) {
                let tmp = (*a)[i];
                (*a)[i] = (*a)[j];
                (*a)[j] = tmp;
            }
            j += 1;
        }
        i += 1;
    }
}

fn bench_backend<B: Backend>(
    name: StringView,
    prefer_hw: bool,
    draws_per_round: u32,
) fails GpuError {
    var idesc = InstanceDesc { .. };
    idesc.debug = DebugLevel.off;
    idesc.allow_software = true;
    let inst = try Instance<B>.create(idesc);
    let ads = inst.adapters();
    if (ads.len() == 0) {
        return ok();
    }
    var ad_idx: usize = 0;
    if (prefer_hw) {
        for (var i: usize = 0; i < ads.len(); i += 1) {
            if (ads[i].kind != AdapterKind.software) {
                ad_idx = i;
                break;
            }
        }
    }
    let ad = ads[ad_idx];
    var dev = try inst.open(&ad, DeviceDesc { .. });

    var rt_usage = Flags<TextureUsage>.empty();
    rt_usage.insert(.color_attachment);
    let rt = try dev.core.create_texture(TextureDesc {
        width: 64,
        height: 64,
        depth: 1,
        mip_levels: 1,
        sample_count: 1,
        format: Format.rgba8_unorm,
        usage: rt_usage,
        clear_color: [0.0, 0.0, 0.0, 1.0],
        clear_depth: 1.0,
    });
    let rt_view = try dev.core.create_texture_view(&rt, TextureViewDesc { .. });

    let empty_vb: VertexBinding[0] = [];
    let empty_va: VertexAttribute[0] = [];
    let pdesc = GraphicsPipelineDesc {
        vs_dxil: rhift_shaders::triangle_vs_dxil(),
        ps_dxil: rhift_shaders::triangle_ps_dxil(),
        vs_spirv: rhift_shaders::triangle_vs_spv(),
        ps_spirv: rhift_shaders::triangle_ps_spv(),
        color_format: Format.rgba8_unorm,
        depth_stencil: DepthStencilState { .. },
        blend: BlendState { .. },
        topology: Topology.triangle_list,
        cull: CullMode.none,
        front_face: FrontFace.cw,
        sample_count: 1,
        push_constant_bytes: gen_triangle::PUSH_CONSTANT_BYTES,
        vertex_bindings: (&empty_vb)[0..0],
        vertex_attributes: (&empty_va)[0..0],
        bind_groups: PipelineBindGroups.none(),
        cache: null,
        color_targets: ColorTargets.none(),
        raster: RasterState.defaults(),
        stencil: StencilState.defaults(),
    };
    let pipe = try dev.core.create_graphics_pipeline(&pdesc);

    var pool = try dev.core.create_command_pool(QueueKind.graphics);
    let draw_args = DrawArgs {
        vertex_count: 3,
        instance_count: 1,
        first_vertex: 0,
        first_instance: 0,
    };
    let push_bytes: u8[40] = [0; 40];
    let rp_att = ColorAttachment {
        view: rt_view.key(),
        load: LoadOp.clear,
        store: StoreOp.store,
        clear_color: [0.0, 0.0, 0.0, 1.0],
        resolve_target: null,
    };
    let rp_desc = RenderPassDesc {
        color: rp_att,
        depth: null,
        width: 64,
        height: 64,
    };
    let mrp_cols: ColorAttachment[1] = [rp_att];
    let mrp_desc = MultiRenderPassDesc {
        colors: (&mrp_cols)[0..1],
        depth_stencil: null,
        width: 64,
        height: 64,
        layer_count: 1,
    };

    var rhift_ns: u64[5] = [0; 5];
    var raw_ns: u64[5] = [0; 5];

    // 1 warmup + 5 measured rounds, alternating Rhift RenderPass.draw vs raw Backend.cmd_draw.
    var round: u32 = 0;
    while (round < 6) {
        // --- A. Safe Rhift RenderPass.draw ---
        {
            var cl = try pool.begin(&dev.core);
            cl.texture_barrier(&rt, ResourceState.undefined, ResourceState.render_target);
            {
                var rp = cl.render(&rp_desc);
                rp.set_pipeline(&pipe);
                rp.set_viewport(Viewport { width: 64.0, height: 64.0, .. });
                rp.set_scissor(Scissor { width: 64, height: 64, .. });
                rp.set_push_constants(0, (&push_bytes)[0..40]);
                let t0 = monotonic_ns();
                var k: u32 = 0;
                while (k < draws_per_round) {
                    rp.draw(draw_args);
                    k += 1;
                }
                let t1 = monotonic_ns();
                if (round > 0) {
                    rhift_ns[(round - 1) as usize] = t1 - t0;
                }
            }
            (move cl).abandon();
        }

        // --- B. Raw HAL Backend.cmd_draw twin ---
        unsafe {
            if let raw_dev = dev.core.raw_handle() {
                let raw_pool = try B.create_command_pool(raw_dev, QueueKind.graphics);
                match B.cmd_begin(raw_dev, raw_pool) {
                    ok(raw_cl) => {
                        let tb: SubresourceTextureBarrier[1] = [SubresourceTextureBarrier {
                            texture: rt.key(),
                            before: ResourceState.undefined,
                            after: ResourceState.render_target,
                            range: TextureSubresourceRange { base_mip: 0, mip_count: 1, base_layer: 0, layer_count: 1 },
                        }];
                        let eb: rhift::BufferBarrier[0] = [];
                        B.cmd_barriers(raw_cl, (&tb)[0..1], (&eb)[0..0]);
                        B.cmd_begin_render_pass(raw_cl, &mrp_desc);
                        B.cmd_set_graphics_pipeline(raw_cl, pipe.key().slot, pipe.key().generation);
                        B.cmd_set_viewport(raw_cl, Viewport { width: 64.0, height: 64.0, .. });
                        B.cmd_set_scissor(raw_cl, Scissor { width: 64, height: 64, .. });
                        B.cmd_set_push_constants(raw_cl, 0, (&push_bytes)[0..40]);
                        let t0 = monotonic_ns();
                        var k: u32 = 0;
                        while (k < draws_per_round) {
                            B.cmd_draw(raw_cl, draw_args);
                            k += 1;
                        }
                        let t1 = monotonic_ns();
                        B.cmd_end_render_pass(raw_cl);
                        B.cmd_abandon(raw_cl);
                        B.destroy_command_pool(raw_pool);
                        if (round > 0) {
                            raw_ns[(round - 1) as usize] = t1 - t0;
                        }
                    },
                    err(e) => {
                        B.destroy_command_pool(raw_pool);
                        return err(e);
                    },
                }
            }
        }

        round += 1;
    }

    sort_u64_5(&mut rhift_ns);
    sort_u64_5(&mut raw_ns);

    discard io::println($"BENCH_CPU {name} {draws_per_round} {rhift_ns[2]} {raw_ns[2]}");

    let idle = rhift::Submission { queue: dev.graphics.id(), serial: dev.graphics.last_submitted() };
    try dev.core.retire_graphics_pipeline(move pipe, idle);
    try dev.core.retire_texture_view(move rt_view, idle);
    try dev.core.retire_texture(move rt, idle);
    try dev.wait_idle();
    discard try dev.core.collect_retired(dev.graphics.id());
    (move dev).close();
    return ok();
}

@target::os("windows")
fn bench_d3d12() fails GpuError {
    try bench_backend<D3d12>("D3D12", true, 20000);
    return ok();
}

@target::os("linux")
fn bench_d3d12() fails GpuError {
    return ok();
}

fn run_all() fails GpuError {
    try bench_backend<Null>("Null", false, 500000);
    try bench_backend<Vulkan>("Vulkan", true, 20000);
    try bench_d3d12();
    return ok();
}

fn main(): i32 {
    match run_all() {
        ok() => { return 0; },
        err(_) => {
            discard io::eprintln("bench_cpu failed");
            return 1;
        },
    }
}
'''

S3_COMMON_BODY = r'''
import rhift;
import rhift::Backend;
import rhift::BlendState;
import rhift::BufUse;
import rhift::BufferDesc;
import rhift::BufferUsage;
import rhift::ColorAttachment;
import rhift::ColorTargets;
import rhift::CommandList;
import rhift::CullMode;
import rhift::DebugLevel;
import rhift::DepthStencilState;
import rhift::DeviceDesc;
import rhift::DrawArgs;
import rhift::Format;
import rhift::FrameGraph;
import rhift::FrontFace;
import rhift::GpuError;
import rhift::GraphRenderPass;
import rhift::GraphicsPipelineDesc;
import rhift::Instance;
import rhift::InstanceDesc;
import rhift::LoadOp;
import rhift::MemoryUsage;
import rhift::PassAccessKind;
import rhift::PipelineBindGroups;
import rhift::QueueKind;
import rhift::RasterState;
import rhift::RenderPassDesc;
import rhift::Resolved;
import rhift::ResourceState;
import rhift::Scissor;
import rhift::StencilState;
import rhift::StoreOp;
import rhift::TexUse;
import rhift::TextureDesc;
import rhift::TextureUsage;
import rhift::TextureViewDesc;
import rhift::Topology;
import rhift::VertexAttribute;
import rhift::VertexBinding;
import rhift::Viewport;
import rhift::Vulkan;
import rhift_shaders;
import rhift_shaders::gen_triangle;
import std::collection::ArrayList;
import std::env;
import std::flags::Flags;
import std::io;
import std::memory::AllocRef;
import std::memory::arena::Arena;

fn run_generic_renderer<B: Backend>() fails GpuError {
    var idesc = InstanceDesc { .. };
    idesc.debug = DebugLevel.off;
    idesc.allow_software = true;
    let inst = try Instance<B>.create(idesc);
    let ads = inst.adapters();
    if (ads.len() == 0) {
        return ok();
    }
    let ad = ads[0];
    var dev = try inst.open(&ad, DeviceDesc { .. });
    var rt_u = Flags<TextureUsage>.empty();
    rt_u.insert(.color_attachment);
    rt_u.insert(.copy_src);
    let rt = try dev.core.create_texture(TextureDesc {
        width: 64,
        height: 64,
        depth: 1,
        mip_levels: 1,
        sample_count: 1,
        format: Format.rgba8_unorm,
        usage: rt_u,
        clear_color: [0.1, 0.2, 0.3, 1.0],
        clear_depth: 1.0,
    });
    let rt_v = try dev.core.create_texture_view(&rt, TextureViewDesc { .. });
    var rb_u = Flags<BufferUsage>.empty();
    rb_u.insert(.copy_dst);
    let rb = try dev.core.create_buffer(BufferDesc {
        size: 256 * 64,
        usage: rb_u,
        memory: MemoryUsage.readback,
    });
    let empty_vb: VertexBinding[0] = [];
    let empty_va: VertexAttribute[0] = [];
    let pd = GraphicsPipelineDesc {
        vs_dxil: rhift_shaders::triangle_vs_dxil(),
        ps_dxil: rhift_shaders::triangle_ps_dxil(),
        vs_spirv: rhift_shaders::triangle_vs_spv(),
        ps_spirv: rhift_shaders::triangle_ps_spv(),
        color_format: Format.rgba8_unorm,
        depth_stencil: DepthStencilState { .. },
        blend: BlendState { .. },
        topology: Topology.triangle_list,
        cull: CullMode.none,
        front_face: FrontFace.cw,
        sample_count: 1,
        push_constant_bytes: gen_triangle::PUSH_CONSTANT_BYTES,
        vertex_bindings: (&empty_vb)[0..0],
        vertex_attributes: (&empty_va)[0..0],
        bind_groups: PipelineBindGroups.none(),
        cache: null,
        color_targets: ColorTargets.none(),
        raster: RasterState.defaults(),
        stencil: StencilState.defaults(),
    };
    let pipe = try dev.core.create_graphics_pipeline(&pd);

    var pool = try dev.core.create_command_pool(QueueKind.graphics);
    var cl = try pool.begin(&dev.core);
    var arena = Arena.new(AllocRef.heap());
    var g = FrameGraph.begin(&arena);
    match g.import_texture(&rt, &rt_v, ResourceState.undefined, ResourceState.copy_src) {
        ok(rt_id) => {
            let p_uses: TexUse[1] = [TexUse.color_clear(rt_id, [0.1, 0.2, 0.3, 1.0])];
            let empty_buf: BufUse[0] = [];
            let p_cb = arena.create(fn(p: &mut GraphRenderPass, _r: &Resolved) {
                p.set_pipeline(&pipe);
                p.set_viewport(Viewport { width: 64.0, height: 64.0, .. });
                p.set_scissor(Scissor { width: 64, height: 64, .. });
                p.draw(DrawArgs { vertex_count: 3, .. });
            });
            discard g.add_render_pass("main", 64, 64, (&p_uses)[0..1], (&empty_buf)[0..0], &*p_cb);
        },
        err(_) => {},
    }
    match g.execute(&dev.core, &mut cl) {
        ok(exec) => {
            cl.copy_texture_to_buffer(&rt, &rb, 64, 64, 256, 0);
            let sub = try dev.graphics.submit(&dev.core, move cl);
            discard try (move exec).retire(&dev.core, sub);
            discard try dev.core.wait(sub, 10000000000);
        },
        err(_) => {
            (move cl).abandon();
        },
    }
    discard move g;
    discard move arena;
    var out = ArrayList<u8>.new();
    try out.try_resize_zeroed(256 * 64);
    try dev.core.read_buffer(&rb, 0, out.as_mut_slice());
    let idle = rhift::Submission { queue: dev.graphics.id(), serial: dev.graphics.last_submitted() };
    try dev.core.retire_graphics_pipeline(move pipe, idle);
    try dev.core.retire_texture_view(move rt_v, idle);
    try dev.core.retire_texture(move rt, idle);
    try dev.core.retire_buffer(move rb, idle);
    try dev.wait_idle();
    discard try dev.core.collect_retired(dev.graphics.id());
    (move dev).close();
    return ok();
}
'''

S3_1BE_MAIN = (
    "module main;\n"
    + S3_COMMON_BODY
    + r'''
fn main(): i32 {
    if (env::args().len() > 99) {
        discard run_generic_renderer<Vulkan>();
    }
    discard io::println("s3_1be ok");
    return 0;
}
'''
)

S3_MULTI_MAIN_WIN = (
    "module main;\nimport rhift::D3d12;\nimport rhift::Null;\n"
    + S3_COMMON_BODY
    + r'''
fn main(): i32 {
    let n = env::args().len();
    if (n == 97) {
        discard run_generic_renderer<Null>();
    } else if (n == 98) {
        discard run_generic_renderer<Vulkan>();
    } else if (n == 99) {
        discard run_generic_renderer<D3d12>();
    }
    discard io::println("s3_multi ok");
    return 0;
}
'''
)

S3_MULTI_MAIN_LINUX = (
    "module main;\nimport rhift::Null;\n"
    + S3_COMMON_BODY
    + r'''
fn main(): i32 {
    let n = env::args().len();
    if (n == 97) {
        discard run_generic_renderer<Null>();
    } else if (n == 98) {
        discard run_generic_renderer<Vulkan>();
    }
    discard io::println("s3_multi ok");
    return 0;
}
'''
)


def write_pkg(pkg_dir: Path, name: str, main_src: str) -> Path:
    src_dir = pkg_dir / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    manifest = pkg_dir / "clynx.toml"
    manifest.write_text(
        f'[package]\nname = "{name}"\nversion = "0.1.0"\nentry = "src/main.cx"\n\n'
        f'[dependencies]\n'
        f'rhift = {{ path = "{toml_path(REPO_ROOT)}", version = "0.1.0" }}\n'
        f'rhift_shaders = {{ path = "{toml_path(REPO_ROOT / "shaders")}", version = "0.1.0" }}\n',
        encoding="utf-8",
    )
    (src_dir / "main.cx").write_text(main_src, encoding="utf-8")
    return manifest


def run_build(crux_bin: Path, manifest: Path) -> tuple[float, Path]:
    t0 = time.perf_counter()
    proc = subprocess.run(
        [str(crux_bin), "build", "--release", "--offline", "--manifest-path", str(manifest)],
        capture_output=True,
        text=True,
        check=False,
    )
    elapsed = time.perf_counter() - t0
    if proc.returncode != 0:
        sys.stderr.write(f"[bench] build failed for {manifest}:\n{proc.stdout}\n{proc.stderr}\n")
        raise RuntimeError(f"crux build failed ({proc.returncode})")
    exe_name = manifest.parent.name + (".exe" if platform.system() == "Windows" else "")
    exe = manifest.parent / ".clynx" / "build" / "release" / exe_name
    if not exe.is_file():
        raise RuntimeError(f"expected output binary missing: {exe}")
    return elapsed, exe


def run_cpu_bench(crux_bin: Path) -> list[dict[str, object]]:
    with tempfile.TemporaryDirectory(prefix="rhift_bench_cpu_") as tmp:
        pkg_dir = Path(tmp) / "bench_cpu"
        manifest = write_pkg(pkg_dir, "bench_cpu", CPU_BENCH_MAIN)
        build_s, exe = run_build(crux_bin, manifest)
        print(f"[bench] built bench_cpu (--release) in {build_s:.2f}s ({exe.stat().st_size / 1024:.1f} KiB)")
        proc = subprocess.run([str(exe)], capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            sys.stderr.write(f"[bench] bench_cpu execution failed:\n{proc.stdout}\n{proc.stderr}\n")
            raise RuntimeError(f"bench_cpu failed ({proc.returncode})")
        rows: list[dict[str, object]] = []
        for line in proc.stdout.splitlines():
            parts = line.strip().split()
            if len(parts) == 5 and parts[0] == "BENCH_CPU":
                backend = parts[1]
                draws = int(parts[2])
                rhift_ns = int(parts[3])
                raw_ns = int(parts[4])
                rhift_per_draw = rhift_ns / draws
                raw_per_draw = raw_ns / draws
                delta_ns = rhift_per_draw - raw_per_draw
                pct = (delta_ns / raw_per_draw * 100.0) if raw_per_draw > 0 else 0.0
                rows.append(
                    {
                        "backend": backend,
                        "draws": draws,
                        "rhift_ns_per_draw": round(rhift_per_draw, 2),
                        "raw_ns_per_draw": round(raw_per_draw, 2),
                        "delta_ns_per_draw": round(delta_ns, 2),
                        "overhead_pct": round(pct, 2),
                    }
                )
                print(
                    f"[bench] CPU {backend:6s} ({draws:6d} draws): "
                    f"Rhift={rhift_per_draw:6.2f} ns/draw  Raw={raw_per_draw:6.2f} ns/draw  "
                    f"delta={delta_ns:+6.2f} ns ({pct:+.2f}%)"
                )
        if not rows:
            raise RuntimeError(f"no BENCH_CPU output lines found:\n{proc.stdout}")
        return rows


def run_s3_bench(crux_bin: Path) -> dict[str, object]:
    is_win = platform.system() == "Windows"
    multi_label = "3be_Null+Vulkan+D3D12" if is_win else "2be_Null+Vulkan"
    multi_src = S3_MULTI_MAIN_WIN if is_win else S3_MULTI_MAIN_LINUX

    with tempfile.TemporaryDirectory(prefix="rhift_bench_s3_") as tmp:
        d1 = Path(tmp) / "s3_1be"
        dm = Path(tmp) / "s3_multi"
        m1 = write_pkg(d1, "s3_1be", S3_1BE_MAIN)
        mm = write_pkg(dm, "s3_multi", multi_src)
        t1, exe1 = run_build(crux_bin, m1)
        tm, exem = run_build(crux_bin, mm)
        sz1 = exe1.stat().st_size
        szm = exem.stat().st_size
        time_ratio = tm / t1 if t1 > 0 else 0.0
        size_ratio = szm / sz1 if sz1 > 0 else 0.0
        print(
            f"[bench] S3 1-backend (Vulkan):           {t1:6.2f}s  {sz1 / 1024:7.1f} KiB ({sz1} B)"
        )
        print(
            f"[bench] S3 multi ({multi_label}): {tm:6.2f}s  {szm / 1024:7.1f} KiB ({szm} B)"
        )
        print(
            f"[bench] S3 ratios (multi / 1be):         time={time_ratio:.2f}x  size={size_ratio:.2f}x"
        )
        return {
            "platform": platform.system().lower(),
            "one_backend": {
                "label": "1be_Vulkan",
                "compile_s": round(t1, 2),
                "binary_bytes": sz1,
                "binary_kib": round(sz1 / 1024.0, 1),
            },
            "multi_backend": {
                "label": multi_label,
                "compile_s": round(tm, 2),
                "binary_bytes": szm,
                "binary_kib": round(szm / 1024.0, 1),
            },
            "compile_ratio": round(time_ratio, 2),
            "size_ratio": round(size_ratio, 2),
        }


def main() -> int:
    ap = argparse.ArgumentParser(description="Rhift CPU recording & S3 monomorphization benchmarks")
    ap.add_argument("--clynx", "--crux", dest="clynx", type=Path, default=default_crux_bin(), help="Path to clynx CLI binary")
    ap.add_argument("--skip-cpu", action="store_true", help="Skip CPU draw microbenchmark")
    ap.add_argument("--skip-s3", action="store_true", help="Skip S3 compile-time/binary-size benchmark")
    ap.add_argument("--json", type=Path, default=None, help="Optional JSON output file")
    args = ap.parse_args()

    if not args.clynx.is_file():
        sys.stderr.write(f"[bench] crux binary not found: {args.clynx}\n")
        return 1

    out: dict[str, object] = {"platform": platform.system().lower()}
    if not args.skip_cpu:
        out["cpu_recording"] = run_cpu_bench(args.clynx)
    if not args.skip_s3:
        out["s3_monomorphization"] = run_s3_bench(args.clynx)
    if args.json:
        args.json.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
