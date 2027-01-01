// Rhift Modern C++20 Header-Only RAII Wrapper (compiles cleanly in C++20 and C++23
// with -fno-exceptions / /EHs-c- and -Wall -Wextra -Werror / /W4 /WX).
#pragma once

#include "rhift.h"

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <new>
#include <span>
#include <string_view>
#include <type_traits>
#include <utility>

namespace rhift {

enum class Status : int32_t {
    Ok = RhiftStatus_ok,
    InvalidArg = RhiftStatus_invalid_arg,
    StaleHandle = RhiftStatus_stale_handle,
    DeviceMismatch = RhiftStatus_device_mismatch,
    Unsupported = RhiftStatus_unsupported,
    OutOfMemory = RhiftStatus_out_of_memory,
    DeviceLost = RhiftStatus_device_lost,
    Timeout = RhiftStatus_timeout,
    SurfaceLost = RhiftStatus_surface_lost,
    BackendError = RhiftStatus_backend_error,
    QueueMismatch = RhiftStatus_queue_mismatch,
    InvalidState = RhiftStatus_invalid_state,
};

constexpr Status to_status(RhiftStatus s) noexcept { return static_cast<Status>(s); }

enum class Backend : uint32_t {
    Null = RhiftBackend_null_backend,
    Vulkan = RhiftBackend_vulkan,
    D3D12 = RhiftBackend_d3d12,
};

enum class DebugLevel : uint32_t {
    Off = RhiftDebugLevel_off,
    Validation = RhiftDebugLevel_validation,
    GpuValidation = RhiftDebugLevel_gpu_validation,
};

enum class AdapterKind : uint32_t {
    Discrete = RhiftAdapterKind_discrete,
    Integrated = RhiftAdapterKind_integrated,
    Software = RhiftAdapterKind_software,
    Other = RhiftAdapterKind_other,
};

enum class QueueKind : uint32_t {
    Graphics = RhiftQueueKind_graphics,
    Compute = RhiftQueueKind_compute,
    Copy = RhiftQueueKind_copy,
};

enum class Format : uint32_t {
    Unknown = RhiftFormat_unknown,
    Rgba8Unorm = RhiftFormat_rgba8_unorm,
    Rgba8Srgb = RhiftFormat_rgba8_srgb,
    Bgra8Unorm = RhiftFormat_bgra8_unorm,
    Bgra8Srgb = RhiftFormat_bgra8_srgb,
    Rgba16Float = RhiftFormat_rgba16_float,
    R32Float = RhiftFormat_r32_float,
    Rg32Float = RhiftFormat_rg32_float,
    Rgb32Float = RhiftFormat_rgb32_float,
    Rgba32Float = RhiftFormat_rgba32_float,
    D32Float = RhiftFormat_d32_float,
    D24UnormS8Uint = RhiftFormat_d24_unorm_s8_uint,
    R8Unorm = RhiftFormat_r8_unorm,
};

enum class MemoryUsage : uint32_t {
    Device = RhiftMemoryUsage_device,
    Upload = RhiftMemoryUsage_upload,
    Readback = RhiftMemoryUsage_readback,
    GpuUpload = RhiftMemoryUsage_gpu_upload,
};

enum class BufferUsage : uint32_t {
    None = 0u,
    Vertex = 1u << 0,
    Index = 1u << 1,
    Uniform = 1u << 2,
    Storage = 1u << 3,
    Indirect = 1u << 4,
    CopySrc = 1u << 5,
    CopyDst = 1u << 6,
};

constexpr BufferUsage operator|(BufferUsage a, BufferUsage b) noexcept {
    return static_cast<BufferUsage>(static_cast<uint32_t>(a) | static_cast<uint32_t>(b));
}
constexpr BufferUsage operator&(BufferUsage a, BufferUsage b) noexcept {
    return static_cast<BufferUsage>(static_cast<uint32_t>(a) & static_cast<uint32_t>(b));
}
constexpr BufferUsage &operator|=(BufferUsage &a, BufferUsage b) noexcept {
    a = a | b;
    return a;
}

enum class TextureUsage : uint32_t {
    None = 0u,
    Sampled = 1u << 0,
    Storage = 1u << 1,
    ColorAttachment = 1u << 2,
    DepthStencil = 1u << 3,
    CopySrc = 1u << 4,
    CopyDst = 1u << 5,
};

constexpr TextureUsage operator|(TextureUsage a, TextureUsage b) noexcept {
    return static_cast<TextureUsage>(static_cast<uint32_t>(a) | static_cast<uint32_t>(b));
}
constexpr TextureUsage operator&(TextureUsage a, TextureUsage b) noexcept {
    return static_cast<TextureUsage>(static_cast<uint32_t>(a) & static_cast<uint32_t>(b));
}
constexpr TextureUsage &operator|=(TextureUsage &a, TextureUsage b) noexcept {
    a = a | b;
    return a;
}

enum class Topology : uint32_t {
    TriangleList = RhiftTopology_triangle_list,
    TriangleStrip = RhiftTopology_triangle_strip,
    LineList = RhiftTopology_line_list,
    PointList = RhiftTopology_point_list,
};

enum class CullMode : uint32_t {
    None = RhiftCullMode_none,
    Front = RhiftCullMode_front,
    Back = RhiftCullMode_back,
};

enum class FrontFace : uint32_t {
    CW = RhiftFrontFace_cw,
    CCW = RhiftFrontFace_ccw,
};

enum class CompareOp : uint32_t {
    Never = RhiftCompareOp_never,
    Less = RhiftCompareOp_less,
    Equal = RhiftCompareOp_equal,
    LessEqual = RhiftCompareOp_less_equal,
    Greater = RhiftCompareOp_greater,
    NotEqual = RhiftCompareOp_not_equal,
    GreaterEqual = RhiftCompareOp_greater_equal,
    Always = RhiftCompareOp_always,
};

enum class BlendFactor : uint32_t {
    Zero = RhiftBlendFactor_zero,
    One = RhiftBlendFactor_one,
    SrcAlpha = RhiftBlendFactor_src_alpha,
    OneMinusSrcAlpha = RhiftBlendFactor_one_minus_src_alpha,
    DstAlpha = RhiftBlendFactor_dst_alpha,
    OneMinusDstAlpha = RhiftBlendFactor_one_minus_dst_alpha,
};

enum class BlendOp : uint32_t {
    Add = RhiftBlendOp_add,
    Subtract = RhiftBlendOp_subtract,
    ReverseSubtract = RhiftBlendOp_reverse_subtract,
    Min = RhiftBlendOp_min,
    Max = RhiftBlendOp_max,
};

enum class ResourceState : uint32_t {
    Undefined = RhiftResourceState_undefined,
    Common = RhiftResourceState_common,
    RenderTarget = RhiftResourceState_render_target,
    DepthWrite = RhiftResourceState_depth_write,
    DepthRead = RhiftResourceState_depth_read,
    ShaderRead = RhiftResourceState_shader_read,
    UnorderedAccess = RhiftResourceState_unordered_access,
    CopySrc = RhiftResourceState_copy_src,
    CopyDst = RhiftResourceState_copy_dst,
    Present = RhiftResourceState_present,
    VertexBuffer = RhiftResourceState_vertex_buffer,
    IndexBuffer = RhiftResourceState_index_buffer,
    UniformBuffer = RhiftResourceState_uniform_buffer,
    IndirectArgument = RhiftResourceState_indirect_argument,
};

enum class WindowKind : uint32_t {
    Headless = RhiftWindowKind_headless,
    Win32 = RhiftWindowKind_win32,
    DComp = RhiftWindowKind_dcomp,
    Xcb = RhiftWindowKind_xcb,
    Wayland = RhiftWindowKind_wayland,
    Android = RhiftWindowKind_android,
};

enum class PresentMode : uint32_t {
    Fifo = RhiftPresentMode_fifo,
    Mailbox = RhiftPresentMode_mailbox,
    Immediate = RhiftPresentMode_immediate,
};

enum class AlphaMode : uint32_t {
    Opaque = RhiftAlphaMode_opaque,
    Premultiplied = RhiftAlphaMode_premultiplied,
};

enum class AcquireStatus : uint32_t {
    Ready = RhiftAcquireStatus_ready,
    Suboptimal = RhiftAcquireStatus_suboptimal,
    OutOfDate = RhiftAcquireStatus_out_of_date,
    Occluded = RhiftAcquireStatus_occluded,
};

enum class BindingKind : uint32_t {
    UniformBuffer = RhiftBindingKind_uniform_buffer,
    StorageBuffer = RhiftBindingKind_storage_buffer,
    SampledTexture = RhiftBindingKind_sampled_texture,
    Sampler = RhiftBindingKind_sampler,
    ReadOnlyStorageBuffer = RhiftBindingKind_read_only_storage_buffer,
    DynamicUniformBuffer = RhiftBindingKind_dynamic_uniform_buffer,
    DynamicStorageBuffer = RhiftBindingKind_dynamic_storage_buffer,
};

enum class ShaderStage : uint32_t {
    None = 0u,
    Vertex = 1u << 0,
    Fragment = 1u << 1,
    Compute = 1u << 2,
};

constexpr ShaderStage operator|(ShaderStage a, ShaderStage b) noexcept {
    return static_cast<ShaderStage>(static_cast<uint32_t>(a) | static_cast<uint32_t>(b));
}
constexpr ShaderStage operator&(ShaderStage a, ShaderStage b) noexcept {
    return static_cast<ShaderStage>(static_cast<uint32_t>(a) & static_cast<uint32_t>(b));
}

enum class FeatureBits : uint32_t {
    DefaultT0 = 0u,
    Depth = 1u << 0,
    Compute = 1u << 1,
    IndirectCount = 1u << 2,
    Bindless = 1u << 3,
    Timeline = 1u << 4,
    DynamicRendering = 1u << 5,
    Swapchain = 1u << 6,
};

constexpr FeatureBits operator|(FeatureBits a, FeatureBits b) noexcept {
    return static_cast<FeatureBits>(static_cast<uint32_t>(a) | static_cast<uint32_t>(b));
}
constexpr FeatureBits operator&(FeatureBits a, FeatureBits b) noexcept {
    return static_cast<FeatureBits>(static_cast<uint32_t>(a) & static_cast<uint32_t>(b));
}
constexpr FeatureBits &operator|=(FeatureBits &a, FeatureBits b) noexcept {
    a = a | b;
    return a;
}

enum class LoadOp : uint32_t {
    Load = RhiftLoadOp_load,
    Clear = RhiftLoadOp_clear,
    DontCare = RhiftLoadOp_dont_care,
};

enum class StoreOp : uint32_t {
    Store = RhiftStoreOp_store,
    DontCare = RhiftStoreOp_dont_care,
};

enum class IndexFormat : uint32_t {
    U16 = RhiftIndexFormat_u16,
    U32 = RhiftIndexFormat_u32,
};

enum class FilterMode : uint32_t {
    Nearest = RhiftFilterMode_nearest,
    Linear = RhiftFilterMode_linear,
};

enum class AddressMode : uint32_t {
    Repeat = RhiftAddressMode_repeat,
    ClampToEdge = RhiftAddressMode_clamp_to_edge,
    MirroredRepeat = RhiftAddressMode_mirrored_repeat,
};

// =========================================================================
// Zero-exception Expected<T> (C++20/C++23 compatible with -fno-exceptions)
// =========================================================================

template <typename T>
class [[nodiscard]] Expected {
public:
    Expected(T &&v) noexcept(std::is_nothrow_move_constructible_v<T>)
        : ok_(true) {
        ::new (static_cast<void *>(&storage_)) T(std::move(v));
    }

    Expected(const T &v) noexcept(std::is_nothrow_copy_constructible_v<T>)
        requires std::is_copy_constructible_v<T>
        : ok_(true) {
        ::new (static_cast<void *>(&storage_)) T(v);
    }

    Expected(Status err) noexcept : ok_(false), err_(err == Status::Ok ? Status::InvalidState : err) {}

    Expected(Expected &&other) noexcept(std::is_nothrow_move_constructible_v<T>)
        : ok_(other.ok_) {
        if (ok_) {
            ::new (static_cast<void *>(&storage_)) T(std::move(other.value_ref()));
        } else {
            err_ = other.err_;
        }
    }

    Expected &operator=(Expected &&other) noexcept(std::is_nothrow_move_constructible_v<T>) {
        if (this != &other) {
            destroy();
            if (other.ok_) {
                ::new (static_cast<void *>(&storage_)) T(std::move(other.value_ref()));
                ok_ = true;
            } else {
                err_ = other.err_;
                ok_ = false;
            }
        }
        return *this;
    }

    Expected(const Expected &) = delete;
    Expected &operator=(const Expected &) = delete;

    ~Expected() noexcept { destroy(); }

    [[nodiscard]] bool has_value() const noexcept { return ok_; }
    [[nodiscard]] explicit operator bool() const noexcept { return ok_; }
    [[nodiscard]] Status error() const noexcept { return ok_ ? Status::Ok : err_; }

    [[nodiscard]] T &value() & noexcept { return value_ref(); }
    [[nodiscard]] const T &value() const & noexcept { return value_ref(); }
    [[nodiscard]] T &&value() && noexcept { return std::move(value_ref()); }
    [[nodiscard]] const T &&value() const && noexcept { return std::move(value_ref()); }

private:
    T &value_ref() noexcept {
        if (!ok_) { std::abort(); }
        return *std::launder(reinterpret_cast<T *>(&storage_));
    }
    const T &value_ref() const noexcept {
        if (!ok_) { std::abort(); }
        return *std::launder(reinterpret_cast<const T *>(&storage_));
    }
    void destroy() noexcept {
        if (ok_) {
            value_ref().~T();
            ok_ = false;
        }
    }

    bool ok_ = false;
    union {
        alignas(T) std::byte storage_[sizeof(T)];
        Status err_;
    };
};

template <>
class [[nodiscard]] Expected<void> {
public:
    constexpr Expected() noexcept : err_(Status::Ok) {}
    constexpr Expected(Status err) noexcept : err_(err) {}

    [[nodiscard]] constexpr bool has_value() const noexcept { return err_ == Status::Ok; }
    [[nodiscard]] constexpr explicit operator bool() const noexcept { return has_value(); }
    [[nodiscard]] constexpr Status error() const noexcept { return err_; }

private:
    Status err_;
};

// =========================================================================
// C++20 Designated-Initializer Descriptor Structs
// =========================================================================

struct InstanceDesc {
    Backend backend = Backend::Vulkan;
    DebugLevel debug = DebugLevel::Off;
    bool allow_software = true;
};

struct AdapterInfo {
    uint32_t index = 0;
    AdapterKind kind = AdapterKind::Other;
    uint32_t vendor_id = 0;
    uint32_t device_id = 0;
    uint32_t max_texture_2d = 0;
    uint32_t max_push_constant_bytes = 0;
    std::array<char, 128> name_buf{};

    [[nodiscard]] std::string_view name() const noexcept {
        size_t len = 0;
        while (len < name_buf.size() && name_buf[len] != '\0') {
            ++len;
        }
        return std::string_view(name_buf.data(), len);
    }
};

struct DeviceDesc {
    uint32_t adapter_index = 0;
    uint32_t frames_in_flight = 2;
    uint32_t features_mask = 0;
};

struct BufferDesc {
    uint64_t size = 0;
    BufferUsage usage = BufferUsage::None;
    MemoryUsage memory = MemoryUsage::Device;
};

struct TextureDesc {
    uint32_t width = 0;
    uint32_t height = 0;
    uint32_t depth = 1;
    uint32_t mip_levels = 1;
    Format format = Format::Rgba8Unorm;
    TextureUsage usage = TextureUsage::None;
    std::array<float, 4> clear_color = {0.0f, 0.0f, 0.0f, 1.0f};
    float clear_depth = 1.0f;
};

struct TextureViewDesc {
    Format format = Format::Unknown;
    uint32_t base_mip = 0;
    uint32_t mip_count = 1;
};

struct SamplerDesc {
    FilterMode min_filter = FilterMode::Linear;
    FilterMode mag_filter = FilterMode::Linear;
    AddressMode address_u = AddressMode::ClampToEdge;
    AddressMode address_v = AddressMode::ClampToEdge;
};

struct DepthStencilState {
    Format format = Format::Unknown;
    bool depth_test = false;
    bool depth_write = false;
    CompareOp compare = CompareOp::Less;
};

struct BlendState {
    bool enabled = false;
    BlendFactor src_color = BlendFactor::One;
    BlendFactor dst_color = BlendFactor::Zero;
    BlendOp color_op = BlendOp::Add;
    BlendFactor src_alpha = BlendFactor::One;
    BlendFactor dst_alpha = BlendFactor::Zero;
    BlendOp alpha_op = BlendOp::Add;
    uint8_t write_mask = 0x0Fu;
};

struct GraphicsPipelineDesc {
    std::span<const uint8_t> vs_dxil{};
    std::span<const uint8_t> ps_dxil{};
    std::span<const uint8_t> vs_spirv{};
    std::span<const uint8_t> ps_spirv{};
    Format color_format = Format::Rgba8Unorm;
    DepthStencilState depth_stencil{};
    BlendState blend{};
    Topology topology = Topology::TriangleList;
    CullMode cull = CullMode::Back;
    FrontFace front_face = FrontFace::CW;
    uint32_t push_constant_bytes = 0;
    std::span<const RhiftVertexBinding> vertex_bindings{};
    std::span<const RhiftVertexAttribute> vertex_attributes{};
    std::span<const RhiftBindGroupLayout> bind_group_layouts{};
};

struct SwapchainDesc {
    WindowKind window_kind = WindowKind::Headless;
    size_t handle0 = 0;
    size_t handle1 = 0;
    uint32_t width = 640;
    uint32_t height = 480;
    Format format = Format::Rgba8Unorm;
    uint32_t buffer_count = 2;
    PresentMode present_mode = PresentMode::Fifo;
    AlphaMode alpha_mode = AlphaMode::Opaque;
    bool waitable = false;
};

struct AcquiredImage {
    AcquireStatus status = AcquireStatus::Ready;
    uint32_t image_index = 0;
    uint32_t width = 0;
    uint32_t height = 0;
    Format format = Format::Unknown;
};

struct BindGroupLayoutEntry {
    uint32_t binding = 0;
    BindingKind kind = BindingKind::UniformBuffer;
    ShaderStage stages = ShaderStage::Compute;
};

struct BindGroupEntry {
    uint32_t binding = 0;
    BindingKind kind = BindingKind::UniformBuffer;
    RhiftBuffer buffer{0};
    uint64_t buffer_offset = 0;
    uint64_t buffer_size = 0;
    RhiftTextureView texture_view{0};
    RhiftSampler sampler{0};
};

struct ComputePipelineDesc {
    std::span<const uint8_t> cs_dxil{};
    std::span<const uint8_t> cs_spirv{};
    uint32_t push_constant_bytes = 0;
    std::span<const RhiftBindGroupLayout> bind_group_layouts{};
};

struct RenderPassDesc {
    uint32_t width = 0;
    uint32_t height = 0;
    RhiftTextureView color_view{0};
    LoadOp color_load = LoadOp::Clear;
    StoreOp color_store = StoreOp::Store;
    std::array<float, 4> clear_color = {0.0f, 0.0f, 0.0f, 1.0f};
    RhiftTextureView depth_view{0};
    LoadOp depth_load = LoadOp::Clear;
    StoreOp depth_store = StoreOp::Store;
    float clear_depth = 1.0f;
    bool depth_read_only = false;
};

struct Viewport {
    float x = 0.0f;
    float y = 0.0f;
    float width = 0.0f;
    float height = 0.0f;
    float min_depth = 0.0f;
    float max_depth = 1.0f;
};

struct Scissor {
    int32_t x = 0;
    int32_t y = 0;
    uint32_t width = 0;
    uint32_t height = 0;
};

struct DrawArgs {
    uint32_t vertex_count = 0;
    uint32_t instance_count = 1;
    uint32_t first_vertex = 0;
    uint32_t first_instance = 0;
};

struct DrawIndexedArgs {
    uint32_t index_count = 0;
    uint32_t instance_count = 1;
    uint32_t first_index = 0;
    int32_t vertex_offset = 0;
    uint32_t first_instance = 0;
};

using Submission = RhiftSubmission;

inline constexpr Submission kImmediateSubmission{0u, 0u, 0ull};
inline constexpr uint64_t kWaitInfiniteNs = ~uint64_t{0};

[[nodiscard]] inline uint32_t abi_version() noexcept { return rhift_abi_version(); }

[[nodiscard]] inline Expected<RhiftVersion> version() noexcept {
    RhiftVersion v{};
    const auto st = to_status(rhift_get_version(&v));
    if (st != Status::Ok) {
        return st;
    }
    return v;
}

// =========================================================================
// Move-only RAII GPU Resource & Object Wrappers
// =========================================================================

class Buffer {
public:
    Buffer() noexcept = default;
    Buffer(RhiftDevice dev, RhiftBuffer h) noexcept : dev_(dev), handle_(h) {}
    Buffer(const Buffer &) = delete;
    Buffer &operator=(const Buffer &) = delete;
    Buffer(Buffer &&o) noexcept : dev_(o.dev_), handle_(o.handle_) { o.dev_.raw = 0; o.handle_.raw = 0; }
    Buffer &operator=(Buffer &&o) noexcept {
        if (this != &o) {
            reset();
            dev_ = o.dev_;
            handle_ = o.handle_;
            o.dev_.raw = 0;
            o.handle_.raw = 0;
        }
        return *this;
    }
    ~Buffer() noexcept { reset(); }

    [[nodiscard]] explicit operator bool() const noexcept { return handle_.raw != 0; }
    [[nodiscard]] RhiftBuffer native() const noexcept { return handle_; }
    [[nodiscard]] RhiftBuffer release() noexcept {
        RhiftBuffer out = handle_;
        handle_.raw = 0;
        return out;
    }

    Expected<void> write(uint64_t offset, std::span<const uint8_t> data) noexcept {
        return to_status(rhift_buffer_write(dev_, handle_, offset, data.data(), data.size()));
    }

    Expected<void> read(uint64_t offset, std::span<uint8_t> out) const noexcept {
        return to_status(rhift_buffer_read(dev_, handle_, offset, out.data(), out.size()));
    }

    Expected<void> retire(Submission after = kImmediateSubmission) noexcept {
        if (handle_.raw == 0) {
            return Status::StaleHandle;
        }
        const auto st = to_status(rhift_buffer_retire(dev_, handle_, after));
        if (st == Status::Ok) {
            (void)release();
        }
        return st;
    }

    void reset() noexcept {
        if (handle_.raw != 0) {
            (void)rhift_buffer_retire(dev_, release(), kImmediateSubmission);
        }
    }

private:
    RhiftDevice dev_{0};
    RhiftBuffer handle_{0};
};

class Texture {
public:
    Texture() noexcept = default;
    Texture(RhiftDevice dev, RhiftTexture h) noexcept : dev_(dev), handle_(h) {}
    Texture(const Texture &) = delete;
    Texture &operator=(const Texture &) = delete;
    Texture(Texture &&o) noexcept : dev_(o.dev_), handle_(o.handle_) { o.dev_.raw = 0; o.handle_.raw = 0; }
    Texture &operator=(Texture &&o) noexcept {
        if (this != &o) {
            reset();
            dev_ = o.dev_;
            handle_ = o.handle_;
            o.dev_.raw = 0;
            o.handle_.raw = 0;
        }
        return *this;
    }
    ~Texture() noexcept { reset(); }

    [[nodiscard]] explicit operator bool() const noexcept { return handle_.raw != 0; }
    [[nodiscard]] RhiftTexture native() const noexcept { return handle_; }
    [[nodiscard]] RhiftTexture release() noexcept {
        RhiftTexture out = handle_;
        handle_.raw = 0;
        return out;
    }

    Expected<void> retire(Submission after = kImmediateSubmission) noexcept {
        if (handle_.raw == 0) {
            return Status::StaleHandle;
        }
        const auto st = to_status(rhift_texture_retire(dev_, handle_, after));
        if (st == Status::Ok) {
            (void)release();
        }
        return st;
    }

    void reset() noexcept {
        if (handle_.raw != 0) {
            (void)rhift_texture_retire(dev_, release(), kImmediateSubmission);
        }
    }

private:
    RhiftDevice dev_{0};
    RhiftTexture handle_{0};
};

class TextureView {
public:
    TextureView() noexcept = default;
    TextureView(RhiftDevice dev, RhiftTextureView h) noexcept : dev_(dev), handle_(h) {}
    TextureView(const TextureView &) = delete;
    TextureView &operator=(const TextureView &) = delete;
    TextureView(TextureView &&o) noexcept : dev_(o.dev_), handle_(o.handle_) { o.dev_.raw = 0; o.handle_.raw = 0; }
    TextureView &operator=(TextureView &&o) noexcept {
        if (this != &o) {
            reset();
            dev_ = o.dev_;
            handle_ = o.handle_;
            o.dev_.raw = 0;
            o.handle_.raw = 0;
        }
        return *this;
    }
    ~TextureView() noexcept { reset(); }

    [[nodiscard]] explicit operator bool() const noexcept { return handle_.raw != 0; }
    [[nodiscard]] RhiftTextureView native() const noexcept { return handle_; }
    [[nodiscard]] RhiftTextureView release() noexcept {
        RhiftTextureView out = handle_;
        handle_.raw = 0;
        return out;
    }

    Expected<void> retire(Submission after = kImmediateSubmission) noexcept {
        if (handle_.raw == 0) {
            return Status::StaleHandle;
        }
        const auto st = to_status(rhift_texture_view_retire(dev_, handle_, after));
        if (st == Status::Ok) {
            (void)release();
        }
        return st;
    }

    void reset() noexcept {
        if (handle_.raw != 0) {
            (void)rhift_texture_view_retire(dev_, release(), kImmediateSubmission);
        }
    }

private:
    RhiftDevice dev_{0};
    RhiftTextureView handle_{0};
};

class Sampler {
public:
    Sampler() noexcept = default;
    Sampler(RhiftDevice dev, RhiftSampler h) noexcept : dev_(dev), handle_(h) {}
    Sampler(const Sampler &) = delete;
    Sampler &operator=(const Sampler &) = delete;
    Sampler(Sampler &&o) noexcept : dev_(o.dev_), handle_(o.handle_) { o.dev_.raw = 0; o.handle_.raw = 0; }
    Sampler &operator=(Sampler &&o) noexcept {
        if (this != &o) {
            reset();
            dev_ = o.dev_;
            handle_ = o.handle_;
            o.dev_.raw = 0;
            o.handle_.raw = 0;
        }
        return *this;
    }
    ~Sampler() noexcept { reset(); }

    [[nodiscard]] explicit operator bool() const noexcept { return handle_.raw != 0; }
    [[nodiscard]] RhiftSampler native() const noexcept { return handle_; }
    [[nodiscard]] RhiftSampler release() noexcept {
        RhiftSampler out = handle_;
        handle_.raw = 0;
        return out;
    }

    Expected<void> retire(Submission after = kImmediateSubmission) noexcept {
        if (handle_.raw == 0) {
            return Status::StaleHandle;
        }
        const auto st = to_status(rhift_sampler_retire(dev_, handle_, after));
        if (st == Status::Ok) {
            (void)release();
        }
        return st;
    }

    void reset() noexcept {
        if (handle_.raw != 0) {
            (void)rhift_sampler_retire(dev_, release(), kImmediateSubmission);
        }
    }

private:
    RhiftDevice dev_{0};
    RhiftSampler handle_{0};
};

class GraphicsPipeline {
public:
    GraphicsPipeline() noexcept = default;
    GraphicsPipeline(RhiftDevice dev, RhiftPipeline h) noexcept : dev_(dev), handle_(h) {}
    GraphicsPipeline(const GraphicsPipeline &) = delete;
    GraphicsPipeline &operator=(const GraphicsPipeline &) = delete;
    GraphicsPipeline(GraphicsPipeline &&o) noexcept : dev_(o.dev_), handle_(o.handle_) { o.dev_.raw = 0; o.handle_.raw = 0; }
    GraphicsPipeline &operator=(GraphicsPipeline &&o) noexcept {
        if (this != &o) {
            reset();
            dev_ = o.dev_;
            handle_ = o.handle_;
            o.dev_.raw = 0;
            o.handle_.raw = 0;
        }
        return *this;
    }
    ~GraphicsPipeline() noexcept { reset(); }

    [[nodiscard]] explicit operator bool() const noexcept { return handle_.raw != 0; }
    [[nodiscard]] RhiftPipeline native() const noexcept { return handle_; }
    [[nodiscard]] RhiftPipeline release() noexcept {
        RhiftPipeline out = handle_;
        handle_.raw = 0;
        return out;
    }

    Expected<void> retire(Submission after = kImmediateSubmission) noexcept {
        if (handle_.raw == 0) {
            return Status::StaleHandle;
        }
        const auto st = to_status(rhift_graphics_pipeline_retire(dev_, handle_, after));
        if (st == Status::Ok) {
            (void)release();
        }
        return st;
    }

    void reset() noexcept {
        if (handle_.raw != 0) {
            (void)rhift_graphics_pipeline_retire(dev_, release(), kImmediateSubmission);
        }
    }

private:
    RhiftDevice dev_{0};
    RhiftPipeline handle_{0};
};

class BindGroupLayout {
public:
    BindGroupLayout() noexcept = default;
    BindGroupLayout(RhiftDevice dev, RhiftBindGroupLayout h) noexcept : dev_(dev), handle_(h) {}
    BindGroupLayout(const BindGroupLayout &) = delete;
    BindGroupLayout &operator=(const BindGroupLayout &) = delete;
    BindGroupLayout(BindGroupLayout &&o) noexcept : dev_(o.dev_), handle_(o.handle_) { o.dev_.raw = 0; o.handle_.raw = 0; }
    BindGroupLayout &operator=(BindGroupLayout &&o) noexcept {
        if (this != &o) {
            reset();
            dev_ = o.dev_;
            handle_ = o.handle_;
            o.dev_.raw = 0;
            o.handle_.raw = 0;
        }
        return *this;
    }
    ~BindGroupLayout() noexcept { reset(); }

    [[nodiscard]] explicit operator bool() const noexcept { return handle_.raw != 0; }
    [[nodiscard]] RhiftBindGroupLayout native() const noexcept { return handle_; }
    [[nodiscard]] RhiftBindGroupLayout release() noexcept {
        RhiftBindGroupLayout out = handle_;
        handle_.raw = 0;
        return out;
    }

    Expected<void> retire(Submission after = kImmediateSubmission) noexcept {
        if (handle_.raw == 0) { return Status::StaleHandle; }
        const auto st = to_status(rhift_bind_group_layout_retire(dev_, handle_, after));
        if (st == Status::Ok) { (void)release(); }
        return st;
    }

    void reset() noexcept {
        if (handle_.raw != 0) {
            (void)rhift_bind_group_layout_retire(dev_, release(), kImmediateSubmission);
        }
    }

private:
    RhiftDevice dev_{0};
    RhiftBindGroupLayout handle_{0};
};

class BindGroup {
public:
    BindGroup() noexcept = default;
    BindGroup(RhiftDevice dev, RhiftBindGroup h) noexcept : dev_(dev), handle_(h) {}
    BindGroup(const BindGroup &) = delete;
    BindGroup &operator=(const BindGroup &) = delete;
    BindGroup(BindGroup &&o) noexcept : dev_(o.dev_), handle_(o.handle_) { o.dev_.raw = 0; o.handle_.raw = 0; }
    BindGroup &operator=(BindGroup &&o) noexcept {
        if (this != &o) {
            reset();
            dev_ = o.dev_;
            handle_ = o.handle_;
            o.dev_.raw = 0;
            o.handle_.raw = 0;
        }
        return *this;
    }
    ~BindGroup() noexcept { reset(); }

    [[nodiscard]] explicit operator bool() const noexcept { return handle_.raw != 0; }
    [[nodiscard]] RhiftBindGroup native() const noexcept { return handle_; }
    [[nodiscard]] RhiftBindGroup release() noexcept {
        RhiftBindGroup out = handle_;
        handle_.raw = 0;
        return out;
    }

    Expected<void> retire(Submission after = kImmediateSubmission) noexcept {
        if (handle_.raw == 0) { return Status::StaleHandle; }
        const auto st = to_status(rhift_bind_group_retire(dev_, handle_, after));
        if (st == Status::Ok) { (void)release(); }
        return st;
    }

    void reset() noexcept {
        if (handle_.raw != 0) {
            (void)rhift_bind_group_retire(dev_, release(), kImmediateSubmission);
        }
    }

private:
    RhiftDevice dev_{0};
    RhiftBindGroup handle_{0};
};

class ComputePipeline {
public:
    ComputePipeline() noexcept = default;
    ComputePipeline(RhiftDevice dev, RhiftComputePipeline h) noexcept : dev_(dev), handle_(h) {}
    ComputePipeline(const ComputePipeline &) = delete;
    ComputePipeline &operator=(const ComputePipeline &) = delete;
    ComputePipeline(ComputePipeline &&o) noexcept : dev_(o.dev_), handle_(o.handle_) { o.dev_.raw = 0; o.handle_.raw = 0; }
    ComputePipeline &operator=(ComputePipeline &&o) noexcept {
        if (this != &o) {
            reset();
            dev_ = o.dev_;
            handle_ = o.handle_;
            o.dev_.raw = 0;
            o.handle_.raw = 0;
        }
        return *this;
    }
    ~ComputePipeline() noexcept { reset(); }

    [[nodiscard]] explicit operator bool() const noexcept { return handle_.raw != 0; }
    [[nodiscard]] RhiftComputePipeline native() const noexcept { return handle_; }
    [[nodiscard]] RhiftComputePipeline release() noexcept {
        RhiftComputePipeline out = handle_;
        handle_.raw = 0;
        return out;
    }

    Expected<void> retire(Submission after = kImmediateSubmission) noexcept {
        if (handle_.raw == 0) { return Status::StaleHandle; }
        const auto st = to_status(rhift_compute_pipeline_retire(dev_, handle_, after));
        if (st == Status::Ok) { (void)release(); }
        return st;
    }

    void reset() noexcept {
        if (handle_.raw != 0) {
            (void)rhift_compute_pipeline_retire(dev_, release(), kImmediateSubmission);
        }
    }

private:
    RhiftDevice dev_{0};
    RhiftComputePipeline handle_{0};
};

class Swapchain {
public:
    Swapchain() noexcept = default;
    Swapchain(RhiftDevice dev, RhiftSwapchain h) noexcept : dev_(dev), handle_(h) {}
    Swapchain(const Swapchain &) = delete;
    Swapchain &operator=(const Swapchain &) = delete;
    Swapchain(Swapchain &&o) noexcept : dev_(o.dev_), handle_(o.handle_) { o.dev_.raw = 0; o.handle_.raw = 0; }
    Swapchain &operator=(Swapchain &&o) noexcept {
        if (this != &o) {
            reset();
            dev_ = o.dev_;
            handle_ = o.handle_;
            o.dev_.raw = 0;
            o.handle_.raw = 0;
        }
        return *this;
    }
    ~Swapchain() noexcept { reset(); }

    [[nodiscard]] explicit operator bool() const noexcept { return handle_.raw != 0; }
    [[nodiscard]] RhiftSwapchain native() const noexcept { return handle_; }
    [[nodiscard]] RhiftSwapchain release() noexcept {
        RhiftSwapchain out = handle_;
        handle_.raw = 0;
        return out;
    }

    Expected<void> resize(uint32_t width, uint32_t height) noexcept {
        return to_status(rhift_swapchain_resize(dev_, handle_, width, height));
    }

    Expected<void> wait_for_frame(uint64_t timeout_ns = kWaitInfiniteNs) noexcept {
        return to_status(rhift_swapchain_wait_for_frame(dev_, handle_, timeout_ns));
    }

    [[nodiscard]] Expected<size_t> wait_handle() const noexcept {
        size_t h = 0;
        const auto st = to_status(rhift_swapchain_wait_handle(dev_, handle_, &h));
        if (st != Status::Ok) { return st; }
        return h;
    }

    [[nodiscard]] Expected<size_t> native_handle() const noexcept {
        size_t h = 0;
        const auto st = to_status(rhift_swapchain_native_handle(dev_, handle_, &h));
        if (st != Status::Ok) { return st; }
        return h;
    }

    [[nodiscard]] Expected<AcquiredImage> acquire(uint64_t timeout_ns = kWaitInfiniteNs) noexcept {
        RhiftAcquiredImage raw{};
        const auto st = to_status(rhift_swapchain_acquire(dev_, handle_, timeout_ns, &raw));
        if (st != Status::Ok) { return st; }
        return AcquiredImage{
            static_cast<AcquireStatus>(raw.status),
            raw.image_index,
            raw.width,
            raw.height,
            static_cast<Format>(raw.format),
        };
    }

    [[nodiscard]] Expected<Submission> present(uint32_t image_index) noexcept {
        Submission sub{};
        const auto st = to_status(rhift_swapchain_present(dev_, handle_, image_index, &sub));
        if (st != Status::Ok) { return st; }
        return sub;
    }

    Expected<void> skip(uint32_t image_index) noexcept {
        return to_status(rhift_swapchain_skip(dev_, handle_, image_index));
    }

    void reset() noexcept {
        if (handle_.raw != 0) {
            RhiftSwapchain h = handle_;
            handle_.raw = 0;
            (void)rhift_swapchain_destroy(dev_, h);
        }
    }

private:
    RhiftDevice dev_{0};
    RhiftSwapchain handle_{0};
};

class CommandList;

class RenderPass {
    friend class CommandList;
    RenderPass(RhiftDevice dev, RhiftCommandList cl) noexcept : dev_(dev), cl_(cl), active_(true) {}

public:
    RenderPass(const RenderPass &) = delete;
    RenderPass &operator=(const RenderPass &) = delete;
    RenderPass(RenderPass &&o) noexcept : dev_(o.dev_), cl_(o.cl_), active_(o.active_) {
        o.active_ = false;
        o.dev_.raw = 0;
        o.cl_.raw = 0;
    }
    RenderPass &operator=(RenderPass &&o) noexcept {
        if (this != &o) {
            (void)end();
            dev_ = o.dev_;
            cl_ = o.cl_;
            active_ = o.active_;
            o.active_ = false;
            o.dev_.raw = 0;
            o.cl_.raw = 0;
        }
        return *this;
    }
    ~RenderPass() noexcept { (void)end(); }

    Expected<void> set_pipeline(const GraphicsPipeline &pipe) noexcept {
        if (!active_) { return Status::InvalidState; }
        return to_status(rhift_cmd_set_pipeline(dev_, cl_, pipe.native()));
    }

    Expected<void> set_bind_group(uint32_t set, const BindGroup &group) noexcept {
        if (!active_) { return Status::InvalidState; }
        return to_status(rhift_cmd_set_bind_group(dev_, cl_, set, group.native()));
    }

    Expected<void> set_viewport(const Viewport &vp) noexcept {
        if (!active_) { return Status::InvalidState; }
        RhiftViewport v{vp.x, vp.y, vp.width, vp.height, vp.min_depth, vp.max_depth};
        return to_status(rhift_cmd_set_viewport(dev_, cl_, &v));
    }

    Expected<void> set_scissor(const Scissor &sc) noexcept {
        if (!active_) { return Status::InvalidState; }
        RhiftScissor s{sc.x, sc.y, sc.width, sc.height};
        return to_status(rhift_cmd_set_scissor(dev_, cl_, &s));
    }

    Expected<void> set_push_constants(uint32_t offset, std::span<const uint8_t> data) noexcept {
        if (!active_) { return Status::InvalidState; }
        if (data.size() > 128u) { return Status::InvalidArg; }
        return to_status(rhift_cmd_set_push_constants(
            dev_, cl_, offset, data.data(), static_cast<uint32_t>(data.size())));
    }

    Expected<void> set_vertex_buffer(uint32_t binding, const Buffer &buf, uint64_t offset, uint32_t stride) noexcept {
        if (!active_) { return Status::InvalidState; }
        return to_status(rhift_cmd_set_vertex_buffer(dev_, cl_, binding, buf.native(), offset, stride));
    }

    Expected<void> set_index_buffer(const Buffer &buf, uint64_t offset, IndexFormat fmt) noexcept {
        if (!active_) { return Status::InvalidState; }
        return to_status(rhift_cmd_set_index_buffer(dev_, cl_, buf.native(), offset, static_cast<RhiftIndexFormat>(fmt)));
    }

    Expected<void> draw(const DrawArgs &args) noexcept {
        if (!active_) { return Status::InvalidState; }
        RhiftDrawArgs a{args.vertex_count, args.instance_count, args.first_vertex, args.first_instance};
        return to_status(rhift_cmd_draw(dev_, cl_, &a));
    }

    Expected<void> draw_indexed(const DrawIndexedArgs &args) noexcept {
        if (!active_) { return Status::InvalidState; }
        RhiftDrawIndexedArgs a{
            args.index_count, args.instance_count, args.first_index, args.vertex_offset, args.first_instance};
        return to_status(rhift_cmd_draw_indexed(dev_, cl_, &a));
    }

    Expected<void> end() noexcept {
        if (!active_) {
            return {};
        }
        active_ = false;
        const auto d = dev_;
        const auto c = cl_;
        dev_.raw = 0;
        cl_.raw = 0;
        return to_status(rhift_cmd_end_render_pass(d, c));
    }

private:
    RhiftDevice dev_{0};
    RhiftCommandList cl_{0};
    bool active_ = false;
};

class ComputePass {
    friend class CommandList;
    ComputePass(RhiftDevice dev, RhiftCommandList cl) noexcept : dev_(dev), cl_(cl), active_(true) {}

public:
    ComputePass(const ComputePass &) = delete;
    ComputePass &operator=(const ComputePass &) = delete;
    ComputePass(ComputePass &&o) noexcept : dev_(o.dev_), cl_(o.cl_), active_(o.active_) {
        o.active_ = false;
        o.dev_.raw = 0;
        o.cl_.raw = 0;
    }
    ComputePass &operator=(ComputePass &&o) noexcept {
        if (this != &o) {
            (void)end();
            dev_ = o.dev_;
            cl_ = o.cl_;
            active_ = o.active_;
            o.active_ = false;
            o.dev_.raw = 0;
            o.cl_.raw = 0;
        }
        return *this;
    }
    ~ComputePass() noexcept { (void)end(); }

    Expected<void> set_pipeline(const ComputePipeline &pipe) noexcept {
        if (!active_) { return Status::InvalidState; }
        return to_status(rhift_cmd_set_compute_pipeline(dev_, cl_, pipe.native()));
    }

    Expected<void> set_bind_group(uint32_t set, const BindGroup &group) noexcept {
        if (!active_) { return Status::InvalidState; }
        return to_status(rhift_cmd_set_compute_bind_group(dev_, cl_, set, group.native()));
    }

    Expected<void> set_push_constants(uint32_t offset, std::span<const uint8_t> data) noexcept {
        if (!active_) { return Status::InvalidState; }
        if (data.size() > 128u) { return Status::InvalidArg; }
        return to_status(rhift_cmd_set_compute_push_constants(
            dev_, cl_, offset, data.data(), static_cast<uint32_t>(data.size())));
    }

    Expected<void> dispatch(uint32_t x, uint32_t y = 1u, uint32_t z = 1u) noexcept {
        if (!active_) { return Status::InvalidState; }
        return to_status(rhift_cmd_dispatch(dev_, cl_, x, y, z));
    }

    Expected<void> end() noexcept {
        if (!active_) { return {}; }
        active_ = false;
        const auto d = dev_;
        const auto c = cl_;
        dev_.raw = 0;
        cl_.raw = 0;
        return to_status(rhift_cmd_end_compute_pass(d, c));
    }

private:
    RhiftDevice dev_{0};
    RhiftCommandList cl_{0};
    bool active_ = false;
};

class CommandList {
public:
    CommandList() noexcept = default;
    CommandList(RhiftDevice dev, RhiftCommandList h) noexcept : dev_(dev), handle_(h) {}
    CommandList(const CommandList &) = delete;
    CommandList &operator=(const CommandList &) = delete;
    CommandList(CommandList &&o) noexcept : dev_(o.dev_), handle_(o.handle_) { o.dev_.raw = 0; o.handle_.raw = 0; }
    CommandList &operator=(CommandList &&o) noexcept {
        if (this != &o) {
            reset();
            dev_ = o.dev_;
            handle_ = o.handle_;
            o.dev_.raw = 0;
            o.handle_.raw = 0;
        }
        return *this;
    }
    ~CommandList() noexcept { reset(); }

    [[nodiscard]] explicit operator bool() const noexcept { return handle_.raw != 0; }
    [[nodiscard]] RhiftCommandList native() const noexcept { return handle_; }
    [[nodiscard]] RhiftCommandList release() noexcept {
        RhiftCommandList out = handle_;
        handle_.raw = 0;
        return out;
    }

    Expected<void> texture_barrier(const Texture &tex, ResourceState before, ResourceState after) noexcept {
        return to_status(rhift_cmd_texture_barrier(
            dev_, handle_, tex.native(), static_cast<RhiftResourceState>(before), static_cast<RhiftResourceState>(after)));
    }

    Expected<void> buffer_barrier(const Buffer &buf, ResourceState before, ResourceState after) noexcept {
        return to_status(rhift_cmd_buffer_barrier(
            dev_, handle_, buf.native(), static_cast<RhiftResourceState>(before), static_cast<RhiftResourceState>(after)));
    }

    Expected<void> copy_buffer(
        const Buffer &src, uint64_t src_offset, const Buffer &dst, uint64_t dst_offset, uint64_t size) noexcept {
        return to_status(rhift_cmd_copy_buffer(dev_, handle_, src.native(), src_offset, dst.native(), dst_offset, size));
    }

    Expected<void> copy_texture_to_buffer(
        const Texture &tex,
        const Buffer &dst,
        uint32_t width,
        uint32_t height,
        uint32_t row_pitch,
        uint64_t buffer_offset = 0) noexcept {
        return to_status(rhift_cmd_copy_texture_to_buffer(
            dev_, handle_, tex.native(), dst.native(), width, height, row_pitch, buffer_offset));
    }

    Expected<void> copy_buffer_to_texture(
        const Buffer &src,
        const Texture &dst,
        uint32_t width,
        uint32_t height,
        uint32_t row_pitch,
        uint64_t buffer_offset = 0) noexcept {
        return to_status(rhift_cmd_copy_buffer_to_texture(
            dev_, handle_, src.native(), dst.native(), width, height, row_pitch, buffer_offset));
    }

    [[nodiscard]] Expected<ComputePass> begin_compute_pass() & noexcept {
        const auto st = to_status(rhift_cmd_begin_compute_pass(dev_, handle_));
        if (st != Status::Ok) { return st; }
        return ComputePass(dev_, handle_);
    }

    [[nodiscard]] Expected<RenderPass> begin_render_pass(const RenderPassDesc &desc) & noexcept {
        RhiftRenderPassDesc d{};
        d.size_bytes = static_cast<uint32_t>(sizeof(RhiftRenderPassDesc));
        d.width = desc.width;
        d.height = desc.height;
        d.has_color = desc.color_view.raw != 0 ? 1u : 0u;
        d.color_view = desc.color_view;
        d.color_load = static_cast<RhiftLoadOp>(desc.color_load);
        d.color_store = static_cast<RhiftStoreOp>(desc.color_store);
        for (size_t i = 0; i < 4; ++i) {
            d.clear_color[i] = desc.clear_color[i];
        }
        d.has_depth = desc.depth_view.raw != 0 ? 1u : 0u;
        d.depth_read_only = desc.depth_read_only ? 1u : 0u;
        d.depth_view = desc.depth_view;
        d.depth_load = static_cast<RhiftLoadOp>(desc.depth_load);
        d.depth_store = static_cast<RhiftStoreOp>(desc.depth_store);
        d.clear_depth = desc.clear_depth;

        const auto st = to_status(rhift_cmd_begin_render_pass(dev_, handle_, &d));
        if (st != Status::Ok) {
            return st;
        }
        return RenderPass(dev_, handle_);
    }

    void reset() noexcept {
        if (handle_.raw != 0) {
            (void)rhift_command_list_abandon(dev_, release());
        }
    }

private:
    RhiftDevice dev_{0};
    RhiftCommandList handle_{0};
};

class CommandPool {
public:
    CommandPool() noexcept = default;
    CommandPool(RhiftDevice dev, RhiftCommandPool h) noexcept : dev_(dev), handle_(h) {}
    CommandPool(const CommandPool &) = delete;
    CommandPool &operator=(const CommandPool &) = delete;
    CommandPool(CommandPool &&o) noexcept : dev_(o.dev_), handle_(o.handle_) { o.dev_.raw = 0; o.handle_.raw = 0; }
    CommandPool &operator=(CommandPool &&o) noexcept {
        if (this != &o) {
            reset();
            dev_ = o.dev_;
            handle_ = o.handle_;
            o.dev_.raw = 0;
            o.handle_.raw = 0;
        }
        return *this;
    }
    ~CommandPool() noexcept { reset(); }

    [[nodiscard]] explicit operator bool() const noexcept { return handle_.raw != 0; }
    [[nodiscard]] RhiftCommandPool native() const noexcept { return handle_; }

    [[nodiscard]] Expected<CommandList> begin() noexcept {
        RhiftCommandList cl{0};
        const auto st = to_status(rhift_command_list_begin(dev_, handle_, &cl));
        if (st != Status::Ok) {
            return st;
        }
        return CommandList(dev_, cl);
    }

    void reset() noexcept {
        if (handle_.raw != 0) {
            RhiftCommandPool h = handle_;
            handle_.raw = 0;
            (void)rhift_command_pool_destroy(dev_, h);
        }
    }

private:
    RhiftDevice dev_{0};
    RhiftCommandPool handle_{0};
};

class Device {
public:
    Device() noexcept = default;
    explicit Device(RhiftDevice h) noexcept : handle_(h) {}
    Device(const Device &) = delete;
    Device &operator=(const Device &) = delete;
    Device(Device &&o) noexcept : handle_(o.handle_) { o.handle_.raw = 0; }
    Device &operator=(Device &&o) noexcept {
        if (this != &o) {
            reset();
            handle_ = o.handle_;
            o.handle_.raw = 0;
        }
        return *this;
    }
    ~Device() noexcept { reset(); }

    [[nodiscard]] explicit operator bool() const noexcept { return handle_.raw != 0; }
    [[nodiscard]] RhiftDevice native() const noexcept { return handle_; }
    [[nodiscard]] RhiftDevice release() noexcept {
        RhiftDevice out = handle_;
        handle_.raw = 0;
        return out;
    }

    [[nodiscard]] Expected<Buffer> create_buffer(const BufferDesc &desc) const noexcept {
        RhiftBufferDesc d{};
        d.size_bytes = static_cast<uint32_t>(sizeof(RhiftBufferDesc));
        d.usage_bits = static_cast<uint32_t>(desc.usage);
        d.size = desc.size;
        d.memory = static_cast<RhiftMemoryUsage>(desc.memory);
        RhiftBuffer h{0};
        const auto st = to_status(rhift_buffer_create(handle_, &d, &h));
        if (st != Status::Ok) {
            return st;
        }
        return Buffer(handle_, h);
    }

    [[nodiscard]] Expected<Texture> create_texture(const TextureDesc &desc) const noexcept {
        RhiftTextureDesc d{};
        d.size_bytes = static_cast<uint32_t>(sizeof(RhiftTextureDesc));
        d.width = desc.width;
        d.height = desc.height;
        d.depth = desc.depth;
        d.mip_levels = desc.mip_levels;
        d.format = static_cast<RhiftFormat>(desc.format);
        d.usage_bits = static_cast<uint32_t>(desc.usage);
        d.clear_depth = desc.clear_depth;
        for (size_t i = 0; i < 4; ++i) {
            d.clear_color[i] = desc.clear_color[i];
        }
        RhiftTexture h{0};
        const auto st = to_status(rhift_texture_create(handle_, &d, &h));
        if (st != Status::Ok) {
            return st;
        }
        return Texture(handle_, h);
    }

    [[nodiscard]] Expected<TextureView> create_texture_view(
        const Texture &tex, const TextureViewDesc &desc = {}) const noexcept {
        RhiftTextureViewDesc d{};
        d.size_bytes = static_cast<uint32_t>(sizeof(RhiftTextureViewDesc));
        d.format = static_cast<RhiftFormat>(desc.format);
        d.base_mip = desc.base_mip;
        d.mip_count = desc.mip_count;
        RhiftTextureView h{0};
        const auto st = to_status(rhift_texture_view_create(handle_, tex.native(), &d, &h));
        if (st != Status::Ok) {
            return st;
        }
        return TextureView(handle_, h);
    }

    [[nodiscard]] Expected<Sampler> create_sampler(const SamplerDesc &desc = {}) const noexcept {
        RhiftSamplerDesc d{};
        d.size_bytes = static_cast<uint32_t>(sizeof(RhiftSamplerDesc));
        d.min_filter = static_cast<RhiftFilterMode>(desc.min_filter);
        d.mag_filter = static_cast<RhiftFilterMode>(desc.mag_filter);
        d.address_u = static_cast<RhiftAddressMode>(desc.address_u);
        d.address_v = static_cast<RhiftAddressMode>(desc.address_v);
        RhiftSampler h{0};
        const auto st = to_status(rhift_sampler_create(handle_, &d, &h));
        if (st != Status::Ok) {
            return st;
        }
        return Sampler(handle_, h);
    }

    [[nodiscard]] Expected<GraphicsPipeline> create_graphics_pipeline(const GraphicsPipelineDesc &desc) const noexcept {
        RhiftGraphicsPipelineDesc d{};
        d.size_bytes = static_cast<uint32_t>(sizeof(RhiftGraphicsPipelineDesc));
        d.color_format = static_cast<RhiftFormat>(desc.color_format);
        d.vs_dxil = desc.vs_dxil.data();
        d.vs_dxil_len = desc.vs_dxil.size();
        d.ps_dxil = desc.ps_dxil.data();
        d.ps_dxil_len = desc.ps_dxil.size();
        d.vs_spirv = desc.vs_spirv.data();
        d.vs_spirv_len = desc.vs_spirv.size();
        d.ps_spirv = desc.ps_spirv.data();
        d.ps_spirv_len = desc.ps_spirv.size();
        d.depth_stencil = RhiftDepthStencilState{
            static_cast<RhiftFormat>(desc.depth_stencil.format),
            desc.depth_stencil.depth_test ? 1u : 0u,
            desc.depth_stencil.depth_write ? 1u : 0u,
            static_cast<RhiftCompareOp>(desc.depth_stencil.compare),
        };
        d.blend = RhiftBlendState{
            desc.blend.enabled ? 1u : 0u,
            static_cast<RhiftBlendFactor>(desc.blend.src_color),
            static_cast<RhiftBlendFactor>(desc.blend.dst_color),
            static_cast<RhiftBlendOp>(desc.blend.color_op),
            static_cast<RhiftBlendFactor>(desc.blend.src_alpha),
            static_cast<RhiftBlendFactor>(desc.blend.dst_alpha),
            static_cast<RhiftBlendOp>(desc.blend.alpha_op),
            static_cast<uint32_t>(desc.blend.write_mask),
        };
        d.topology = static_cast<RhiftTopology>(desc.topology);
        d.cull = static_cast<RhiftCullMode>(desc.cull);
        d.front_face = static_cast<RhiftFrontFace>(desc.front_face);
        d.push_constant_bytes = desc.push_constant_bytes;
        d.vertex_bindings = desc.vertex_bindings.data();
        d.vertex_binding_count = desc.vertex_bindings.size();
        d.vertex_attributes = desc.vertex_attributes.data();
        d.vertex_attribute_count = desc.vertex_attributes.size();
        if (desc.bind_group_layouts.size() > 4u) { return Status::InvalidArg; }
        d.bind_group_layout_count = static_cast<uint32_t>(desc.bind_group_layouts.size());
        for (size_t i = 0; i < desc.bind_group_layouts.size(); ++i) {
            d.bind_group_layouts[i] = desc.bind_group_layouts[i];
        }

        RhiftPipeline h{0};
        const auto st = to_status(rhift_graphics_pipeline_create(handle_, &d, &h));
        if (st != Status::Ok) {
            return st;
        }
        return GraphicsPipeline(handle_, h);
    }

    [[nodiscard]] Expected<Swapchain> create_swapchain(const SwapchainDesc &desc) const noexcept {
        RhiftSwapchainDesc d{};
        d.size_bytes = static_cast<uint32_t>(sizeof(RhiftSwapchainDesc));
        d.window_kind = static_cast<RhiftWindowKind>(desc.window_kind);
        d.handle0 = desc.handle0;
        d.handle1 = desc.handle1;
        d.width = desc.width;
        d.height = desc.height;
        d.format = static_cast<RhiftFormat>(desc.format);
        d.buffer_count = desc.buffer_count;
        d.present_mode = static_cast<RhiftPresentMode>(desc.present_mode);
        d.alpha_mode = static_cast<RhiftAlphaMode>(desc.alpha_mode);
        d.waitable = desc.waitable ? 1u : 0u;
        RhiftSwapchain h{0};
        const auto st = to_status(rhift_swapchain_create(handle_, &d, &h));
        if (st != Status::Ok) { return st; }
        return Swapchain(handle_, h);
    }

    [[nodiscard]] Expected<BindGroupLayout> create_bind_group_layout(
        std::span<const BindGroupLayoutEntry> entries) const noexcept {
        if (entries.size() > 16u) { return Status::InvalidArg; }
        std::array<RhiftBindGroupLayoutEntry, 16> raw{};
        for (size_t i = 0; i < entries.size(); ++i) {
            raw[i].binding = entries[i].binding;
            raw[i].kind = static_cast<RhiftBindingKind>(entries[i].kind);
            raw[i].stage_bits = static_cast<uint32_t>(entries[i].stages);
        }
        RhiftBindGroupLayoutDesc d{};
        d.size_bytes = static_cast<uint32_t>(sizeof(RhiftBindGroupLayoutDesc));
        d.entry_count = static_cast<uint32_t>(entries.size());
        d.entries = entries.empty() ? nullptr : raw.data();
        RhiftBindGroupLayout h{0};
        const auto st = to_status(rhift_bind_group_layout_create(handle_, &d, &h));
        if (st != Status::Ok) { return st; }
        return BindGroupLayout(handle_, h);
    }

    [[nodiscard]] Expected<BindGroup> create_bind_group(
        const BindGroupLayout &layout, std::span<const BindGroupEntry> entries) const noexcept {
        if (entries.size() > 16u) { return Status::InvalidArg; }
        std::array<RhiftBindGroupEntry, 16> raw{};
        for (size_t i = 0; i < entries.size(); ++i) {
            raw[i].binding = entries[i].binding;
            raw[i].kind = static_cast<RhiftBindingKind>(entries[i].kind);
            raw[i].buffer = entries[i].buffer;
            raw[i].buffer_offset = entries[i].buffer_offset;
            raw[i].buffer_size = entries[i].buffer_size;
            raw[i].texture_view = entries[i].texture_view;
            raw[i].sampler = entries[i].sampler;
        }
        RhiftBindGroupDesc d{};
        d.size_bytes = static_cast<uint32_t>(sizeof(RhiftBindGroupDesc));
        d.entry_count = static_cast<uint32_t>(entries.size());
        d.layout = layout.native();
        d.entries = entries.empty() ? nullptr : raw.data();
        RhiftBindGroup h{0};
        const auto st = to_status(rhift_bind_group_create(handle_, &d, &h));
        if (st != Status::Ok) { return st; }
        return BindGroup(handle_, h);
    }

    [[nodiscard]] Expected<ComputePipeline> create_compute_pipeline(const ComputePipelineDesc &desc) const noexcept {
        if (desc.bind_group_layouts.size() > 4u) { return Status::InvalidArg; }
        RhiftComputePipelineDesc d{};
        d.size_bytes = static_cast<uint32_t>(sizeof(RhiftComputePipelineDesc));
        d.push_constant_bytes = desc.push_constant_bytes;
        d.cs_dxil = desc.cs_dxil.data();
        d.cs_dxil_len = desc.cs_dxil.size();
        d.cs_spirv = desc.cs_spirv.data();
        d.cs_spirv_len = desc.cs_spirv.size();
        d.bind_group_layout_count = static_cast<uint32_t>(desc.bind_group_layouts.size());
        for (size_t i = 0; i < desc.bind_group_layouts.size(); ++i) {
            d.bind_group_layouts[i] = desc.bind_group_layouts[i];
        }
        RhiftComputePipeline h{0};
        const auto st = to_status(rhift_compute_pipeline_create(handle_, &d, &h));
        if (st != Status::Ok) { return st; }
        return ComputePipeline(handle_, h);
    }

    [[nodiscard]] Expected<CommandPool> create_command_pool(QueueKind kind = QueueKind::Graphics) const noexcept {
        RhiftCommandPool h{0};
        const auto st = to_status(rhift_command_pool_create(handle_, static_cast<RhiftQueueKind>(kind), &h));
        if (st != Status::Ok) {
            return st;
        }
        return CommandPool(handle_, h);
    }

    [[nodiscard]] Expected<Submission> submit(CommandList &&cl) const noexcept {
        Submission sub{};
        const auto st = to_status(rhift_queue_submit(handle_, cl.native(), &sub));
        if (st != Status::Ok) {
            // Release cl only if rhift_queue_submit consumed it into the backend (not a pre-submit validation failure).
            if (st != Status::InvalidArg && st != Status::StaleHandle &&
                st != Status::DeviceMismatch && st != Status::InvalidState) {
                (void)cl.release();
            }
            return st;
        }
        (void)cl.release();
        return sub;
    }

    Expected<void> wait(Submission sub, uint64_t timeout_ns = kWaitInfiniteNs) const noexcept {
        return to_status(rhift_queue_wait(handle_, sub, timeout_ns));
    }

    Expected<void> wait_idle() const noexcept { return to_status(rhift_device_wait_idle(handle_)); }

    [[nodiscard]] Expected<uint64_t> collect_retired() const noexcept {
        uint64_t freed = 0;
        const auto st = to_status(rhift_device_collect_retired(handle_, &freed));
        if (st != Status::Ok) {
            return st;
        }
        return freed;
    }

    [[nodiscard]] Expected<uint64_t> pending_retire_count() const noexcept {
        uint64_t count = 0;
        const auto st = to_status(rhift_device_pending_retire_count(handle_, &count));
        if (st != Status::Ok) {
            return st;
        }
        return count;
    }

    [[nodiscard]] Expected<uint64_t> debug_message_count() const noexcept {
        uint64_t count = 0;
        const auto st = to_status(rhift_device_debug_message_count(handle_, &count));
        if (st != Status::Ok) {
            return st;
        }
        return count;
    }

    void reset() noexcept {
        if (handle_.raw != 0) {
            (void)rhift_device_destroy(release());
        }
    }

private:
    RhiftDevice handle_{0};
};

class Instance {
public:
    Instance() noexcept = default;
    explicit Instance(RhiftInstance h) noexcept : handle_(h) {}
    Instance(const Instance &) = delete;
    Instance &operator=(const Instance &) = delete;
    Instance(Instance &&o) noexcept : handle_(o.handle_) { o.handle_.raw = 0; }
    Instance &operator=(Instance &&o) noexcept {
        if (this != &o) {
            reset();
            handle_ = o.handle_;
            o.handle_.raw = 0;
        }
        return *this;
    }
    ~Instance() noexcept { reset(); }

    [[nodiscard]] static Expected<Instance> create(const InstanceDesc &desc = {}) noexcept {
        RhiftInstanceDesc d{};
        d.size_bytes = static_cast<uint32_t>(sizeof(RhiftInstanceDesc));
        d.backend = static_cast<RhiftBackend>(desc.backend);
        d.debug = static_cast<RhiftDebugLevel>(desc.debug);
        d.allow_software = desc.allow_software ? 1u : 0u;
        RhiftInstance h{0};
        const auto st = to_status(rhift_instance_create(&d, &h));
        if (st != Status::Ok) {
            return st;
        }
        return Instance(h);
    }

    [[nodiscard]] explicit operator bool() const noexcept { return handle_.raw != 0; }
    [[nodiscard]] RhiftInstance native() const noexcept { return handle_; }

    [[nodiscard]] Expected<uint32_t> adapter_count() const noexcept {
        uint32_t n = 0;
        const auto st = to_status(rhift_instance_adapter_count(handle_, &n));
        if (st != Status::Ok) {
            return st;
        }
        return n;
    }

    [[nodiscard]] Expected<AdapterInfo> adapter_info(uint32_t index) const noexcept {
        RhiftAdapterInfo raw{};
        const auto st = to_status(rhift_instance_adapter_info(handle_, index, &raw));
        if (st != Status::Ok) {
            return st;
        }
        AdapterInfo out{};
        out.index = raw.index;
        out.kind = static_cast<AdapterKind>(raw.kind);
        out.vendor_id = raw.vendor_id;
        out.device_id = raw.device_id;
        out.max_texture_2d = raw.max_texture_2d;
        out.max_push_constant_bytes = raw.max_push_constant_bytes;
        for (size_t i = 0; i < 128; ++i) {
            out.name_buf[i] = static_cast<char>(raw.name[i]);
        }
        return out;
    }

    [[nodiscard]] Expected<Device> open_device(const DeviceDesc &desc = {}) const noexcept {
        RhiftDeviceDesc d{};
        d.size_bytes = static_cast<uint32_t>(sizeof(RhiftDeviceDesc));
        d.adapter_index = desc.adapter_index;
        d.frames_in_flight = desc.frames_in_flight;
        d.features_mask = desc.features_mask;
        RhiftDevice h{0};
        const auto st = to_status(rhift_device_create(handle_, &d, &h));
        if (st != Status::Ok) {
            return st;
        }
        return Device(h);
    }

    void reset() noexcept {
        if (handle_.raw != 0) {
            RhiftInstance h = handle_;
            handle_.raw = 0;
            (void)rhift_instance_destroy(h);
        }
    }

private:
    RhiftInstance handle_{0};
};

} // namespace rhift
