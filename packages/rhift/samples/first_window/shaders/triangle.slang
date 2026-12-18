// First window. Slang to DXIL and SPIR-V.
// Push constants carry flat color and 3 clip-space 2D positions (40 bytes, zero padding)
// so both D3D12 (root constants) and Vulkan (push constants) draw the exact triangle
// golden geometry bit-for-bit without needing a vertex buffer.
struct Push {
    float4 color;
    float2 v0;
    float2 v1;
    float2 v2;
};

[[vk::push_constant]] ConstantBuffer<Push> push : register(b0, space0);

[shader("vertex")]
float4 vs_main(uint vid : SV_VertexID) : SV_Position {
    float2 p = vid == 0u ? push.v0 : (vid == 1u ? push.v1 : push.v2);
    return float4(p, 0.0, 1.0);
}

[shader("fragment")]
float4 ps_main() : SV_Target {
    return push.color;
}
