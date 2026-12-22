// Primary 64 B QuadInstance UI uber-shader (solid, borders/dashed, gradients, shadows, glyphs, images).
// BindGroup 0 (`space1` on D3D12, set 0 on Vulkan):
//   binding 0 (b0, space1): FrameUniforms
//   binding 1 (t1, space1): StructuredBuffer<QuadInstance> (read-only SSBO)
//   binding 2 (t2, space1): StructuredBuffer<PaintWord> (read-only SSBO)
//   binding 3 (t3, space1): Texture2D<float4> (atlas or sampled image)
//   binding 4 (s4, space1): SamplerState
#include "common.slang"

[[vk::binding(0, 0)]] ConstantBuffer<FrameUniforms> g_frame : register(b0, space1);
[[vk::binding(1, 0)]] StructuredBuffer<QuadInstance> g_quads : register(t1, space1);
[[vk::binding(2, 0)]] StructuredBuffer<PaintWord> g_paint_words : register(t2, space1);
[[vk::binding(3, 0)]] Texture2D<float4> g_atlas_tex : register(t3, space1);
[[vk::binding(4, 0)]] SamplerState g_linear_sampler : register(s4, space1);

struct VsOut {
    float4 sv_pos : SV_Position;
    float2 px_pos : TEXCOORD0;
    nointerpolation uint quad_idx : TEXCOORD1;
};

[shader("vertex")]
VsOut vs_main(uint vertex_id : SV_VertexID, uint instance_id : SV_InstanceID) {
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
    uint kind = q.flags & 0xFu;
    bool pad_aa = (kind == QUAD_KIND_SOLID || kind == QUAD_KIND_BORDER || kind == QUAD_KIND_GRADIENT || kind == QUAD_KIND_IMAGE || kind == QUAD_KIND_LINE || kind == QUAD_KIND_CIRCLE);
    float pad = pad_aa ? 1.0 : 0.0;
    float2 corner = CORNERS[vertex_id % 6u];
    float2 pos = (q.rect.xy - pad) + corner * (q.rect.zw + 2.0 * pad);
    float2 ndc = pos * g_frame.inv_viewport * float2(2.0, -2.0) + float2(-1.0, 1.0);

    VsOut o;
    o.sv_pos = float4(ndc, 0.0, 1.0);
    o.px_pos = pos;
    o.quad_idx = qidx;
    return o;
}

float4 sample_gradient(QuadInstance q, float2 pos) {
    float4 geom = g_paint_words[q.payload_offset].data;
    uint stop_count = clamp((q.flags >> 16) & 0xFFFFu, 2u, 8u);
    float t = 0.0;
    if ((q.flags & QUAD_FLAG_RADIAL_GRADIENT) != 0u) {
        float dist = length(pos - geom.xy);
        t = saturate((dist - geom.z) / max(geom.w - geom.z, 1e-4));
    } else {
        float2 dir = geom.zw - geom.xy;
        float len2 = max(dot(dir, dir), 1e-4);
        t = saturate(dot(pos - geom.xy, dir) / len2);
    }

    float prev_off = g_paint_words[q.payload_offset + 1u].data.x;
    float4 prev_col = g_paint_words[q.payload_offset + 2u].data;
    if (t <= prev_off) { return prev_col; }

    for (uint i = 1u; i < stop_count; i++) {
        float cur_off = g_paint_words[q.payload_offset + 1u + i * 2u].data.x;
        float4 cur_col = g_paint_words[q.payload_offset + 2u + i * 2u].data;
        if (t <= cur_off) {
            float u = saturate((t - prev_off) / max(cur_off - prev_off, 1e-4));
            return lerp(prev_col, cur_col, u);
        }
        prev_off = cur_off;
        prev_col = cur_col;
    }
    return prev_col;
}

[shader("fragment")]
float4 ps_main(VsOut inp) : SV_Target0 {
    QuadInstance q = g_quads[inp.quad_idx];

    // Clip rect anti-aliased edge test.
    float2 clip_d = max(q.clip.xy - inp.px_pos, inp.px_pos - (q.clip.xy + q.clip.zw));
    float clip_mask = saturate(0.5 - max(clip_d.x, clip_d.y));
    if (clip_mask <= 0.0) { discard; }

    uint kind = q.flags & 0xFu;
    float group_op = float((q.flags >> 4) & 0xFFu) / 255.0;
    float4 radii = unpack_4u8(q.style.x);

    if (kind == QUAD_KIND_SHADOW) {
        float4 box_rect = g_paint_words[q.payload_offset].data;
        float2 params = g_paint_words[q.payload_offset + 1u].data.xy;
        float cov = eval_rounded_box_shadow(inp.px_pos, box_rect, params.x, params.y);
        float4 sc = unpack_rgba8(q.style.y);
        return float4(sc.rgb, sc.a * cov * group_op * clip_mask);
    }

    if (kind == QUAD_KIND_LINE) {
        float4 seg = g_paint_words[q.payload_offset].data;
        float half_w = max(q.uv.x, 0.25);
        float d = sd_segment(inp.px_pos, seg.xy, seg.zw) - half_w;
        float aa = smoothstep(0.55, -0.55, d);
        if (aa <= 0.0) { discard; }
        float4 col = unpack_rgba8(q.style.y);
        return float4(col.rgb, col.a * aa * group_op * clip_mask);
    }

    if (kind == QUAD_KIND_CIRCLE) {
        float2 center = q.rect.xy + 0.5 * q.rect.zw;
        float outer_r = 0.5 * min(q.rect.z, q.rect.w);
        float dist = length(inp.px_pos - center);
        float d_outer = dist - outer_r;
        float outer_cov = smoothstep(0.55, -0.55, d_outer);
        if (outer_cov <= 0.0) { discard; }
        float stroke_w = max(q.uv.x, 0.0);
        float4 fill_col = unpack_rgba8(q.style.y);
        float4 stroke_col = unpack_rgba8(q.style.z);
        if (stroke_w <= 0.0 || stroke_col.a <= 0.0) {
            return float4(fill_col.rgb, fill_col.a * outer_cov * group_op * clip_mask);
        }
        float inner_r = max(outer_r - stroke_w, 0.0);
        float inner_cov = (inner_r > 0.0) ? smoothstep(0.55, -0.55, dist - inner_r) : 0.0;
        float border_cov = max(outer_cov - inner_cov, 0.0);
        float fa = fill_col.a * inner_cov;
        float ba = stroke_col.a * border_cov;
        float total_a = fa + ba;
        if (total_a <= 0.0) { discard; }
        if (fa <= 0.0) {
            return float4(stroke_col.rgb, ba * group_op * clip_mask);
        }
        if (ba <= 0.0) {
            return float4(fill_col.rgb, fa * group_op * clip_mask);
        }
        float3 lin_mix = (srgb_to_linear(fill_col.rgb) * fa + srgb_to_linear(stroke_col.rgb) * ba) / total_a;
        return float4(linear_to_srgb(lin_mix), total_a * group_op * clip_mask);
    }

    float2 local_uv = (inp.px_pos - q.rect.xy) / max(q.rect.zw, float2(1e-4, 1e-4));

    if (kind == QUAD_KIND_GLYPH_A8 || kind == QUAD_KIND_GLYPH_SUBPIXEL) {
        float4 uv_rect = g_paint_words[q.payload_offset].data;
        float2 auv = lerp(uv_rect.xy, uv_rect.zw, local_uv);
        float4 tc = g_atlas_tex.Sample(g_linear_sampler, auv);
        float4 gc = unpack_rgba8(q.style.y);
        float raw_a = (kind == QUAD_KIND_GLYPH_A8) ? tc.r : dot(tc.rgb, float3(0.299, 0.587, 0.114));
        float luma = dot(gc.rgb, float3(0.299, 0.587, 0.114));
        float gamma = lerp(0.76, 1.04, luma);
        float alpha = pow(saturate(raw_a), gamma);
        return float4(gc.rgb, gc.a * alpha * group_op * clip_mask);
    }

    if (kind == QUAD_KIND_IMAGE) {
        float4 uv_rect = g_paint_words[q.payload_offset].data;
        float2 iuv = lerp(uv_rect.xy, uv_rect.zw, saturate(local_uv));
        float4 sample_col = g_atlas_tex.Sample(g_linear_sampler, iuv);
        float4 tint = unpack_rgba8(q.style.y);
        float2 half_size = 0.5 * q.rect.zw;
        float max_r = min(half_size.x, half_size.y);
        float4 clamped_r = min(radii, float4(max_r, max_r, max_r, max_r));
        float d = sd_rounded_box(inp.px_pos - (q.rect.xy + half_size), half_size, clamped_r);
        float aa = smoothstep(0.55, -0.55, d);
        if (aa <= 0.0) { discard; }
        return float4(sample_col.rgb * tint.rgb, sample_col.a * tint.a * aa * group_op * clip_mask);
    }

    static const float2 RGSS[4] = {
        float2(-0.375, -0.125),
        float2( 0.125, -0.375),
        float2( 0.375,  0.125),
        float2(-0.125,  0.375),
    };

    float2 half_size = 0.5 * q.rect.zw;
    float2 p = inp.px_pos - (q.rect.xy + half_size);
    float max_r = min(half_size.x, half_size.y);
    float4 clamped_r = min(radii, float4(max_r, max_r, max_r, max_r));
    bool is_rounded = max(max(clamped_r.x, clamped_r.y), max(clamped_r.z, clamped_r.w)) > 0.0;

    float4 fill_col = (kind == QUAD_KIND_GRADIENT) ? sample_gradient(q, inp.px_pos) : unpack_rgba8(q.style.y);
    float4 border_col = unpack_rgba8(q.style.z);
    float4 bw = unpack_4u8(q.style.w); // T, R, B, L
    float max_b = max(max(bw.x, bw.y), max(bw.z, bw.w));

    float2 inner_half = max(half_size - 0.5 * float2(bw.w + bw.y, bw.x + bw.z), float2(0.0, 0.0));
    float2 inner_shift = 0.5 * float2(bw.w - bw.y, bw.x - bw.z);
    float4 inner_r = max(
        clamped_r - float4(max(bw.w, bw.x), max(bw.y, bw.x), max(bw.y, bw.z), max(bw.w, bw.z)),
        float4(0.0, 0.0, 0.0, 0.0)
    );

    float outer_cov = 0.0;
    float inner_cov = 0.0;
    float border_cov = 0.0;
    if (!is_rounded) {
        float d_outer = sd_rounded_box(p, half_size, clamped_r);
        outer_cov = saturate(0.5 - d_outer);
        if (outer_cov <= 0.0) { discard; }
        if (max_b <= 0.0) {
            return float4(fill_col.rgb, fill_col.a * outer_cov * group_op * clip_mask);
        }
        float d_inner = sd_rounded_box(p - inner_shift, inner_half, inner_r);
        inner_cov = saturate(0.5 - d_inner);
        border_cov = max(outer_cov - inner_cov, 0.0);
    } else {
        if (max_b <= 0.0) {
            [unroll]
            for (int k = 0; k < 4; k++) {
                float d_o = sd_rounded_box(p + RGSS[k], half_size, clamped_r);
                outer_cov += smoothstep(0.5, -0.5, d_o);
            }
            outer_cov *= 0.25;
            if (outer_cov <= 0.0) { discard; }
            return float4(fill_col.rgb, fill_col.a * outer_cov * group_op * clip_mask);
        }
        [unroll]
        for (int k = 0; k < 4; k++) {
            float2 pk = p + RGSS[k];
            float d_o = sd_rounded_box(pk, half_size, clamped_r);
            float oc = smoothstep(0.5, -0.5, d_o);
            float d_i = sd_rounded_box(pk - inner_shift, inner_half, inner_r);
            float ic = smoothstep(0.5, -0.5, d_i);
            outer_cov += oc;
            inner_cov += ic;
            border_cov += max(oc - ic, 0.0);
        }
        outer_cov *= 0.25;
        inner_cov *= 0.25;
        border_cov *= 0.25;
        if (outer_cov <= 0.0) { discard; }
    }

    if ((q.flags & QUAD_FLAG_DASHED_BORDER) != 0u) {
        float4 dparams = g_paint_words[q.payload_offset].data;
        float period = max(dparams.x + dparams.y, 1.0);
        bool is_circle = (abs(half_size.x - half_size.y) < 0.5) && (clamped_r.x >= half_size.x - 0.5);
        float adj_period = period;
        float dash_len = dparams.x;
        float phase = 0.0;
        if (is_circle) {
            float r_mid = max(half_size.x - 0.5 * max_b, 1.0);
            float circ = 6.2831853 * r_mid;
            float n_dashes = max(round(circ / period), 4.0);
            adj_period = circ / n_dashes;
            dash_len = adj_period * (dparams.x / period);
            float perim = (atan2(p.y, p.x) + 3.14159265) * r_mid;
            phase = perim - adj_period * floor(perim / adj_period);
        } else {
            float perim_coord = abs(p.x) + abs(p.y) + 0.125;
            phase = perim_coord - adj_period * floor(perim_coord / adj_period);
        }
        float signed_d = (phase <= dash_len)
            ? min(phase, dash_len - phase)
            : -min(phase - dash_len, adj_period - phase);
        border_cov *= saturate(signed_d + 0.5);
    }

    float fa = fill_col.a * inner_cov;
    float ba = border_col.a * border_cov;
    float total_a = fa + ba;
    if (total_a <= 0.0) { discard; }
    if (fa <= 0.0) {
        return float4(border_col.rgb, ba * group_op * clip_mask);
    }
    if (ba <= 0.0) {
        return float4(fill_col.rgb, fa * group_op * clip_mask);
    }
    float3 lin_mix = (srgb_to_linear(fill_col.rgb) * fa + srgb_to_linear(border_col.rgb) * ba) / total_a;
    return float4(linear_to_srgb(lin_mix), total_a * group_op * clip_mask);
}
