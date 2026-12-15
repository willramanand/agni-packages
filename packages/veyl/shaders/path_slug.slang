// SPDX-License-Identifier: Apache-2.0 OR MIT
// Slug / GPUI #66809 quadratic Bezier winding-number coverage shader.
// Matches CPU reference `eval_curve_winding` & `0x2E74` root eligibility in `src/render/path.agni`.
// BindGroup 0 (`space1` on D3D12, set 0 on Vulkan):
//   binding 0 (b0, space1): FrameUniforms
//   binding 1 (t1, space1): StructuredBuffer<QuadInstance> (read-only SSBO)
//   binding 2 (t2, space1): StructuredBuffer<PaintWord> (read-only SSBO)
#include "common.slang"

[[vk::binding(0, 0)]] ConstantBuffer<FrameUniforms> g_frame : register(b0, space1);
[[vk::binding(1, 0)]] StructuredBuffer<QuadInstance> g_quads : register(t1, space1);
[[vk::binding(2, 0)]] StructuredBuffer<PaintWord> g_paint_words : register(t2, space1);

struct PathVsOut {
    float4 sv_pos : SV_Position;
    float2 px_pos : TEXCOORD0;
    nointerpolation uint tile_idx : TEXCOORD1;
};

[shader("vertex")]
PathVsOut vs_main(uint vertex_id : SV_VertexID, uint instance_id : SV_InstanceID) {
    static const float2 CORNERS[6] = {
        float2(0.0, 0.0),
        float2(1.0, 0.0),
        float2(0.0, 1.0),
        float2(1.0, 0.0),
        float2(1.0, 1.0),
        float2(0.0, 1.0),
    };
    uint qidx = g_frame.first_quad + instance_id;
    QuadInstance q = g_quads[qidx];
    float2 corner = CORNERS[vertex_id % 6u];
    float2 pos = q.rect.xy + corner * q.rect.zw;
    float2 ndc = pos * g_frame.inv_viewport * float2(2.0, -2.0) + float2(-1.0, 1.0);

    PathVsOut o;
    o.sv_pos = float4(ndc, 0.0, 1.0);
    o.px_pos = pos;
    o.tile_idx = qidx;
    return o;
}

float eval_tile_coverage(QuadInstance q, float2 pos) {
    uint curve_count = (q.flags >> 16) & 0xFFFFu;
    bool even_odd = (q.flags & QUAD_FLAG_PATH_EVEN_ODD) != 0u;
    float winding_h = 0.0;
    float winding_v = 0.0;
    float w_h = 0.0;
    float w_v = 0.0;

    for (uint i = 0u; i < curve_count; i++) {
        uint word_idx = q.payload_offset + i * 2u;
        float4 w0 = g_paint_words[word_idx].data;
        float4 w1 = g_paint_words[word_idx + 1u].data;

        float2 p0 = w0.xy - pos;
        float2 p1 = w0.zw - pos;
        float2 p2 = w1.xy - pos;

        // Horizontal (+X) ray test at y = 0
        uint code = ((p0.y >= 0.0) ? 1u : 0u)
                  | ((p1.y >= 0.0) ? 2u : 0u)
                  | ((p2.y >= 0.0) ? 4u : 0u);
        if (code != 0u && code != 7u) {
            uint shift = code * 2u;
            bool use_r1 = ((0x2E74u >> shift) & 1u) != 0u;
            bool use_r2 = ((0x2E74u >> (shift + 1u)) & 1u) != 0u;
            if (use_r1 || use_r2) {
                float2 a = p0 - 2.0 * p1 + p2;
                float2 bh = p0 - p1;
                if (abs(a.y) < 1e-5) {
                    float denom = p0.y - p2.y;
                    if (abs(denom) >= 1e-6) {
                        float t = p0.y / denom;
                        float xt = (a.x * t - 2.0 * bh.x) * t + p0.x;
                        float cov = saturate(xt + 0.5);
                        if (use_r1) { winding_h -= cov; w_h = max(w_h, saturate(1.0 - 2.0 * abs(xt))); }
                        if (use_r2) { winding_h += cov; w_h = max(w_h, saturate(1.0 - 2.0 * abs(xt))); }
                    }
                } else {
                    float disc = bh.y * bh.y - a.y * p0.y;
                    if (disc >= 0.0) {
                        float d = sqrt(disc);
                        if (use_r1) {
                            float t1 = (bh.y > 0.0) ? (p0.y / (bh.y + d)) : ((bh.y - d) / a.y);
                            float xt1 = (a.x * t1 - 2.0 * bh.x) * t1 + p0.x;
                            winding_h -= saturate(xt1 + 0.5);
                            w_h = max(w_h, saturate(1.0 - 2.0 * abs(xt1)));
                        }
                        if (use_r2) {
                            float t2 = (bh.y < 0.0) ? (p0.y / (bh.y - d)) : ((bh.y + d) / a.y);
                            float xt2 = (a.x * t2 - 2.0 * bh.x) * t2 + p0.x;
                            winding_h += saturate(xt2 + 0.5);
                            w_h = max(w_h, saturate(1.0 - 2.0 * abs(xt2)));
                        }
                    }
                }
            }
        }

        // Vertical (+Y) ray test at x = 0 (swapped axes)
        float2 q0 = p0.yx;
        float2 q1 = p1.yx;
        float2 q2 = p2.yx;
        uint vcode = ((q0.y >= 0.0) ? 1u : 0u)
                   | ((q1.y >= 0.0) ? 2u : 0u)
                   | ((q2.y >= 0.0) ? 4u : 0u);
        if (vcode != 0u && vcode != 7u) {
            uint vshift = vcode * 2u;
            bool v_r1 = ((0x2E74u >> vshift) & 1u) != 0u;
            bool v_r2 = ((0x2E74u >> (vshift + 1u)) & 1u) != 0u;
            if (v_r1 || v_r2) {
                float2 va = q0 - 2.0 * q1 + q2;
                float2 vbh = q0 - q1;
                if (abs(va.y) < 1e-5) {
                    float vdenom = q0.y - q2.y;
                    if (abs(vdenom) >= 1e-6) {
                        float vt = q0.y / vdenom;
                        float yt = (va.x * vt - 2.0 * vbh.x) * vt + q0.x;
                        float vcov = saturate(yt + 0.5);
                        if (v_r1) { winding_v -= vcov; w_v = max(w_v, saturate(1.0 - 2.0 * abs(yt))); }
                        if (v_r2) { winding_v += vcov; w_v = max(w_v, saturate(1.0 - 2.0 * abs(yt))); }
                    }
                } else {
                    float vdisc = vbh.y * vbh.y - va.y * q0.y;
                    if (vdisc >= 0.0) {
                        float vd = sqrt(vdisc);
                        if (v_r1) {
                            float vt1 = (vbh.y > 0.0) ? (q0.y / (vbh.y + vd)) : ((vbh.y - vd) / va.y);
                            float yt1 = (va.x * vt1 - 2.0 * vbh.x) * vt1 + q0.x;
                            winding_v -= saturate(yt1 + 0.5);
                            w_v = max(w_v, saturate(1.0 - 2.0 * abs(yt1)));
                        }
                        if (v_r2) {
                            float vt2 = (vbh.y < 0.0) ? (q0.y / (vbh.y - vd)) : ((vbh.y + vd) / va.y);
                            float yt2 = (va.x * vt2 - 2.0 * vbh.x) * vt2 + q0.x;
                            winding_v += saturate(yt2 + 0.5);
                            w_v = max(w_v, saturate(1.0 - 2.0 * abs(yt2)));
                        }
                    }
                }
            }
        }
    }

    float cov_h = even_odd
        ? saturate(1.0 - abs(fmod(abs(winding_h), 2.0) - 1.0))
        : saturate(abs(winding_h));
    float cov_v = even_odd
        ? saturate(1.0 - abs(fmod(abs(winding_v), 2.0) - 1.0))
        : saturate(abs(winding_v));
    float w_sum = w_h + w_v;
    return (w_sum > 1e-4)
        ? saturate((cov_h * w_h + cov_v * w_v) / w_sum)
        : saturate(0.5 * (cov_h + cov_v));
}

[shader("fragment")]
float4 ps_main(PathVsOut inp) : SV_Target0 {
    QuadInstance q = g_quads[inp.tile_idx];
    float2 clip_d = max(q.clip.xy - inp.px_pos, inp.px_pos - (q.clip.xy + q.clip.zw));
    float clip_mask = saturate(0.5 - max(clip_d.x, clip_d.y));
    if (clip_mask <= 0.0) { discard; }

    static const float2 RGSS[4] = {
        float2(-0.375, -0.125),
        float2( 0.125, -0.375),
        float2( 0.375,  0.125),
        float2(-0.125,  0.375),
    };
    float cov = 0.0;
    [unroll]
    for (int k = 0; k < 4; k++) {
        cov += eval_tile_coverage(q, inp.px_pos + RGSS[k]);
    }
    cov *= 0.25;
    if (cov <= 0.0) { discard; }

    float group_op = float((q.flags >> 4) & 0xFFu) / 255.0;
    float4 col = unpack_rgba8(q.style.y);
    return float4(col.rgb, col.a * cov * group_op * clip_mask);
}
