// Shared Slang structs, SDFs, and analytic shadow helpers matching src/render/backend.agni.
// SPDX-License-Identifier: Apache-2.0 OR MIT

#pragma once

static const uint QUAD_KIND_SOLID          = 0u;
static const uint QUAD_KIND_BORDER         = 1u;
static const uint QUAD_KIND_GLYPH_A8       = 2u;
static const uint QUAD_KIND_GLYPH_SUBPIXEL = 3u;
static const uint QUAD_KIND_IMAGE          = 4u;
static const uint QUAD_KIND_GRADIENT       = 5u;
static const uint QUAD_KIND_BACKDROP       = 6u;
static const uint QUAD_KIND_PATH_TILE      = 7u;
static const uint QUAD_KIND_SHADOW         = 8u;
static const uint QUAD_KIND_LINE           = 9u;
static const uint QUAD_KIND_CIRCLE         = 10u;

static const uint QUAD_FLAG_DASHED_BORDER   = 1u << 12;
static const uint QUAD_FLAG_RADIAL_GRADIENT = 1u << 12;
static const uint QUAD_FLAG_PATH_EVEN_ODD   = 1u << 12;

/// Exact 64-byte mirror of Crux `render::backend::QuadInstance`.
struct QuadInstance {
    float4 rect;          // (x, y, w, h)
    float4 clip;          // (clip_x, clip_y, clip_w, clip_h)
    uint4  style;         // (radii_packed, color_rgba, border_rgba, border_w_packed)
    float2 uv;            // (uv_x, uv_y)
    uint   flags;         // bits 0..3 = kind, bits 4..11 = opacity, bit 12+ = subflags, bits 16..31 = count
    uint   payload_offset;
};

/// Exact 16-byte mirror of Crux `render::backend::PaintWord`.
struct PaintWord {
    float4 data;
};

struct FrameUniforms {
    float2 viewport_size;
    float2 inv_viewport;
    uint   first_quad;
    uint   frame_flags;
    float  time_sec;
    uint   _pad0;
};

float4 unpack_rgba8(uint packed) {
    return float4(
        float((packed >> 24) & 0xFFu) / 255.0,
        float((packed >> 16) & 0xFFu) / 255.0,
        float((packed >> 8) & 0xFFu) / 255.0,
        float(packed & 0xFFu) / 255.0
    );
}

float4 unpack_4u8(uint packed) {
    return float4(
        float(packed & 0xFFu),
        float((packed >> 8) & 0xFFu),
        float((packed >> 16) & 0xFFu),
        float((packed >> 24) & 0xFFu)
    );
}

float3 srgb_to_linear(float3 c) {
    float3 lo = c / 12.92;
    float3 hi = pow(max((c + 0.055) / 1.055, 0.0), float3(2.4, 2.4, 2.4));
    return select(c <= 0.04045, lo, hi);
}

float3 linear_to_srgb(float3 c) {
    float3 cl = max(c, 0.0);
    float3 lo = cl * 12.92;
    float3 hi = 1.055 * pow(cl, float3(1.0 / 2.4, 1.0 / 2.4, 1.0 / 2.4)) - 0.055;
    return select(cl <= 0.0031308, lo, hi);
}

float sd_rounded_box(float2 p, float2 half_size, float4 radii) {
    // radii = (tl, tr, br, bl)
    float2 r_top = (p.x > 0.0) ? float2(radii.y, radii.z) : float2(radii.x, radii.w);
    float r = (p.y > 0.0) ? r_top.y : r_top.x;
    r = clamp(r, 0.0, min(half_size.x, half_size.y));
    float2 q = abs(p) - half_size + r;
    return min(max(q.x, q.y), 0.0) + length(max(q, 0.0)) - r;
}

float sd_segment(float2 p, float2 a, float2 b) {
    float2 pa = p - a;
    float2 ba = b - a;
    float denom = dot(ba, ba);
    float h = (denom > 1e-6) ? saturate(dot(pa, ba) / denom) : 0.0;
    return length(pa - ba * h);
}

/// Fast rational approximation to erf(x), adapted from Raph Levien's analytic blurred box shadow technique (Apache-2.0 / MIT).
float erf_approx(float x) {
    float s = sign(x);
    float a = abs(x);
    float t = 1.0 + (0.278393 + (0.230389 + (0.000972 + 0.078108 * a) * a) * a) * a;
    float t2 = t * t;
    return s - s / (t2 * t2);
}

float shadow_box_row(float x0, float x1, float sigma) {
    float inv_s = rcp(max(sigma * 1.41421356, 1e-4));
    return 0.5 * (erf_approx(x1 * inv_s) - erf_approx(x0 * inv_s));
}

/// Evaluates analytic Gaussian blurred rounded-box shadow coverage at pixel position `pos`.
float eval_rounded_box_shadow(float2 pos, float4 box_rect, float sigma, float corner_r) {
    float2 center = box_rect.xy + 0.5 * box_rect.zw;
    float2 half_ext = max(0.5 * box_rect.zw, float2(1e-3, 1e-3));
    float r = clamp(corner_r, 0.0, min(half_ext.x, half_ext.y));
    float2 rel = pos - center;

    if (sigma < 0.25) {
        float d = sd_rounded_box(rel, half_ext, float4(r, r, r, r));
        return saturate(0.5 - d);
    }

    float low_y = rel.y - half_ext.y;
    float high_y = rel.y + half_ext.y;
    float start_y = clamp(-3.0 * sigma, low_y, high_y);
    float end_y = clamp(3.0 * sigma, low_y, high_y);

    float accum = 0.0;
    const int SAMPLES = 4;
    float step_y = (end_y - start_y) / float(SAMPLES);
    float inv_sqrt_2pi_s = 0.39894228 / sigma;

    [unroll]
    for (int i = 0; i < SAMPLES; i++) {
        float y = start_y + (float(i) + 0.5) * step_y;
        float dy = abs(y - rel.y) - (half_ext.y - r);
        float inset = (dy > 0.0) ? (r - sqrt(max(r * r - dy * dy, 0.0))) : 0.0;
        float span = max(half_ext.x - inset, 0.0);
        float row_cov = shadow_box_row(rel.x - span, rel.x + span, sigma);
        float weight = exp(-0.5 * (y * y) / (sigma * sigma)) * inv_sqrt_2pi_s;
        accum += row_cov * weight * step_y;
    }
    return saturate(accum);
}
