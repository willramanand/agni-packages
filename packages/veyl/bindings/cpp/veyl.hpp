#ifndef VEYL_CPP_VENEER_HPP
#define VEYL_CPP_VENEER_HPP

#include <cstdint>
#include <cstddef>
#include <vector>
#include <functional>
#include <memory>
#include <optional>
#include <string>
#include <string_view>
#include <utility>

#include "veyl/veyl.h"
#include "veyl/veyl_framework.h"

namespace veyl {

enum class Status : int32_t {
    Ok = VEYL_OK,
    Queued = VEYL_QUEUED,
    InvalidArgument = VEYL_INVALID_ARGUMENT,
    StaleHandle = VEYL_STALE_HANDLE,
    WrongThread = VEYL_WRONG_THREAD,
    VersionUnsupported = VEYL_VERSION_UNSUPPORTED,
    SchemaMismatch = VEYL_SCHEMA_MISMATCH,
    TypeMismatch = VEYL_TYPE_MISMATCH,
    ReadOnly = VEYL_READ_ONLY,
    MissingImport = VEYL_MISSING_IMPORT,
    Unsupported = VEYL_UNSUPPORTED,
    BudgetExhausted = VEYL_BUDGET_EXHAUSTED,
    CallbackFailed = VEYL_CALLBACK_FAILED,
    VmFailed = VEYL_VM_FAILED,
    Reentrant = VEYL_REENTRANT,
    BufferTooSmall = VEYL_BUFFER_TOO_SMALL,
    NotFound = VEYL_NOT_FOUND,
    Busy = VEYL_BUSY,
    EditActive = VEYL_EDIT_ACTIVE,
    ModelInconsistent = VEYL_MODEL_INCONSISTENT,
    DuplicateKey = VEYL_DUPLICATE_KEY,
    InvalidUtf8 = VEYL_INVALID_UTF8,
    NonFinite = VEYL_NON_FINITE,
    BundleInvalid = VEYL_BUNDLE_INVALID,
    AppClosed = VEYL_APP_CLOSED,
    OutOfMemory = VEYL_OUT_OF_MEMORY,
    Internal = VEYL_INTERNAL
};

constexpr bool is_ok(VeylStatus s) noexcept { return s >= 0; }

inline const char* status_name(const VeylEngineApi* eng, VeylStatus s) noexcept {
    if (eng != nullptr && eng->status_name != nullptr) {
        return eng->status_name(s);
    }
    return "UNKNOWN";
}

template <typename T>
class Result final {
public:
    static Result ok(T value) noexcept {
        return Result(std::move(value), VEYL_OK);
    }

    static Result err(VeylStatus s) noexcept {
        return Result(s);
    }

    bool is_ok() const noexcept { return status_ == VEYL_OK && value_.has_value(); }
    explicit operator bool() const noexcept { return is_ok(); }
    VeylStatus status() const noexcept { return status_; }

    const T& value() const & { return *value_; }
    T& value() & { return *value_; }
    T&& value() && { return std::move(*value_); }
    T take() && { return std::move(*value_); }

private:
    Result(T val, VeylStatus s) noexcept : value_(std::move(val)), status_(s) {}
    explicit Result(VeylStatus s) noexcept : value_(std::nullopt), status_(s) {}

    std::optional<T> value_;
    VeylStatus status_ = VEYL_OK;
};

template <>
class Result<void> final {
public:
    static Result<void> ok() noexcept { return Result<void>(VEYL_OK); }
    static Result<void> err(VeylStatus s) noexcept { return Result<void>(s); }

    bool is_ok() const noexcept { return status_ >= 0; }
    explicit operator bool() const noexcept { return is_ok(); }
    VeylStatus status() const noexcept { return status_; }

private:
    explicit Result(VeylStatus s) noexcept : status_(s) {}
    VeylStatus status_ = VEYL_OK;
};

struct Api final {
    const VeylEngineApi* eng = nullptr;
    const VeylFrameworkApi* fw = nullptr;
    const VeylDebugApi* debug = nullptr;
    const VeylDataApi* data = nullptr;

    using GetApiFn = VeylStatus (*)(uint32_t, uint32_t, uint32_t, const void**);

    static Result<Api> discover(GetApiFn fn = &veyl_get_api) noexcept {
        if (fn == nullptr) {
            return Result<Api>::err(VEYL_INVALID_ARGUMENT);
        }
        const void* raw_eng = nullptr;
        VeylStatus st = fn(VEYL_API_ENGINE, VEYL_ENGINE_ABI_MAJOR, sizeof(VeylEngineApi), &raw_eng);
        if (st != VEYL_OK || raw_eng == nullptr) {
            return Result<Api>::err(st == VEYL_OK ? VEYL_INTERNAL : st);
        }
        const void* raw_fw = nullptr;
        st = fn(VEYL_API_FRAMEWORK, VEYL_FRAMEWORK_ABI_MAJOR, sizeof(VeylFrameworkApi), &raw_fw);
        if (st != VEYL_OK || raw_fw == nullptr) {
            return Result<Api>::err(st == VEYL_OK ? VEYL_INTERNAL : st);
        }
        Api out;
        out.eng = static_cast<const VeylEngineApi*>(raw_eng);
        out.fw = static_cast<const VeylFrameworkApi*>(raw_fw);
        // Both extensions are optional. Older runtimes remain usable for
        // ordinary framework operations without either table.
        const void* raw = nullptr;
        if (fn(VEYL_API_DEBUG, VEYL_DEBUG_ABI_MAJOR, sizeof(VeylDebugApi), &raw) == VEYL_OK && raw) {
            const auto* d = static_cast<const VeylDebugApi*>(raw);
            if (d->header.struct_size >= sizeof(*d) && d->header.major == VEYL_DEBUG_ABI_MAJOR &&
                d->header.minor >= VEYL_DEBUG_ABI_MINOR) out.debug = d;
        }
        raw = nullptr;
        // Data 1.0 is usable for set_list. Check its advertised tail before
        // dereferencing any member added in 1.1.
        constexpr uint32_t prefix = offsetof(VeylDataApi, set_value);
        if (fn(VEYL_API_DATA, VEYL_DATA_ABI_MAJOR, prefix, &raw) == VEYL_OK && raw) {
            const auto* d = static_cast<const VeylDataApi*>(raw);
            if (d->header.struct_size >= prefix && d->header.major == VEYL_DATA_ABI_MAJOR) out.data = d;
        }
        return Result<Api>::ok(out);
    }

    bool valid() const noexcept { return eng != nullptr && fw != nullptr; }
};

namespace detail {

struct CallbackState final {
    std::function<void(const VeylEvent&)> fn;

    static VeylStatus invoke(void* ud1, void* /*ud2*/, const void* ev_raw) noexcept {
        if (ud1 == nullptr || ev_raw == nullptr) {
            return VEYL_INVALID_ARGUMENT;
        }
        auto* state = static_cast<CallbackState*>(ud1);
        const auto* ev = static_cast<const VeylEvent*>(ev_raw);
        try {
            state->fn(*ev);
            return VEYL_OK;
        } catch (...) {
            return VEYL_CALLBACK_FAILED;
        }
    }

    static void drop(void* ud1, void* /*ud2*/) noexcept {
        delete static_cast<CallbackState*>(ud1);
    }
};

struct PostState final {
    std::function<void()> fn;

    static void invoke(void* ud1, void* /*ud2*/) noexcept {
        if (ud1 == nullptr) {
            return;
        }
        auto* state = static_cast<PostState*>(ud1);
        try {
            state->fn();
        } catch (...) {
        }
    }

    static void drop(void* ud1, void* /*ud2*/) noexcept {
        delete static_cast<PostState*>(ud1);
    }
};

inline VeylStr to_veyl_str(std::string_view sv) noexcept {
    return VeylStr{ sv.data(), sv.size() };
}

} // namespace detail

class Subscription final {
public:
    Subscription() noexcept = default;
    Subscription(Api api, VeylSub h) noexcept : api_(api), handle_(h) {}
    ~Subscription() { reset(); }

    Subscription(const Subscription&) = delete;
    Subscription& operator=(const Subscription&) = delete;

    Subscription(Subscription&& other) noexcept
        : api_(other.api_), handle_(other.handle_) {
        other.handle_ = 0;
    }

    Subscription& operator=(Subscription&& other) noexcept {
        if (this != &other) {
            reset();
            api_ = other.api_;
            handle_ = other.handle_;
            other.handle_ = 0;
        }
        return *this;
    }

    void reset() noexcept {
        if (handle_ != 0 && api_.fw != nullptr && api_.fw->off != nullptr) {
            (void)api_.fw->off(handle_);
        }
        handle_ = 0;
    }

    VeylSub handle() const noexcept { return handle_; }
    explicit operator bool() const noexcept { return handle_ != 0; }

private:
    Api api_{};
    VeylSub handle_ = 0;
};

class Plugin final {
public:
    Plugin() noexcept = default;
    Plugin(Api api, VeylPlugin h) noexcept : api_(api), handle_(h) {}
    // Finish all unmounts before destroying the final wrapper.
    ~Plugin() { (void)reset(); }

    Plugin(const Plugin&) = delete;
    Plugin& operator=(const Plugin&) = delete;

    Plugin(Plugin&& other) noexcept : api_(other.api_), handle_(other.handle_) {
        other.handle_ = 0;
    }

    Plugin& operator=(Plugin&& other) noexcept {
        if (this != &other) {
            if (!reset().is_ok()) return *this;
            api_ = other.api_;
            handle_ = other.handle_;
            other.handle_ = 0;
        }
        return *this;
    }

    // On VEYL_BUSY retain the handle and retry after the final detach.
    Result<void> reset() noexcept {
        if (handle_ == 0) return Result<void>::ok();
        if (api_.eng == nullptr || api_.eng->handle_release == nullptr) {
            return Result<void>::err(VEYL_INVALID_ARGUMENT);
        }
        const auto status = api_.eng->handle_release(handle_);
        if (status != VEYL_OK) return Result<void>::err(status);
        handle_ = 0;
        return Result<void>::ok();
    }

    const Api& api() const noexcept { return api_; }
    VeylPlugin handle() const noexcept { return handle_; }
    explicit operator bool() const noexcept { return handle_ != 0; }

private:
    Api api_{};
    VeylPlugin handle_ = 0;
};

class Poster final {
public:
    Poster() noexcept = default;
    Poster(Api api, VeylPoster h) noexcept : api_(api), handle_(h) {}
    ~Poster() { reset(); }

    Poster(const Poster&) = delete;
    Poster& operator=(const Poster&) = delete;

    Poster(Poster&& other) noexcept : api_(other.api_), handle_(other.handle_) {
        other.handle_ = 0;
    }

    Poster& operator=(Poster&& other) noexcept {
        if (this != &other) {
            reset();
            api_ = other.api_;
            handle_ = other.handle_;
            other.handle_ = 0;
        }
        return *this;
    }

    void reset() noexcept {
        if (handle_ != 0 && api_.eng != nullptr && api_.eng->poster_release != nullptr) {
            (void)api_.eng->poster_release(handle_);
        }
        handle_ = 0;
    }

    Result<void> post(std::function<void()> fn) const {
        if (handle_ == 0 || !api_.valid() || !fn) {
            return Result<void>::err(VEYL_INVALID_ARGUMENT);
        }
        auto state = std::make_unique<detail::PostState>(detail::PostState{ std::move(fn) });
        const VeylStatus st = api_.eng->post(
            handle_,
            &detail::PostState::invoke,
            state.get(),
            nullptr,
            &detail::PostState::drop
        );
        if (st == VEYL_OK) {
            state.release();
            return Result<void>::ok();
        }
        return Result<void>::err(st);
    }

    VeylPoster handle() const noexcept { return handle_; }
    explicit operator bool() const noexcept { return handle_ != 0; }

private:
    Api api_{};
    VeylPoster handle_ = 0;
};

class Window;
class Bundle;
class Component;
class Instance;

class Batch final {
public:
    Batch(Api api, VeylApp app) noexcept : api_(api), app_(app), active_(true) {}
    ~Batch() { abort(); }

    Batch(const Batch&) = delete;
    Batch& operator=(const Batch&) = delete;

    Batch(Batch&& other) noexcept
        : api_(other.api_), app_(other.app_), active_(other.active_) {
        other.active_ = false;
    }

    Result<void> commit() noexcept {
        if (!active_) {
            return Result<void>::err(VEYL_INVALID_ARGUMENT);
        }
        active_ = false;
        const VeylStatus st = api_.fw->batch_commit(app_);
        return st == VEYL_OK ? Result<void>::ok() : Result<void>::err(st);
    }

    void abort() noexcept {
        if (active_ && app_ != 0 && api_.fw != nullptr && api_.fw->batch_abort != nullptr) {
            (void)api_.fw->batch_abort(app_);
        }
        active_ = false;
    }

private:
    Api api_{};
    VeylApp app_ = 0;
    bool active_ = false;
};

class App final {
public:
    App() noexcept = default;
    App(Api api, VeylApp h) noexcept : api_(api), handle_(h) {}
    ~App() { reset(); }

    App(const App&) = delete;
    App& operator=(const App&) = delete;

    App(App&& other) noexcept : api_(other.api_), handle_(other.handle_) {
        other.handle_ = 0;
    }

    App& operator=(App&& other) noexcept {
        if (this != &other) {
            reset();
            api_ = other.api_;
            handle_ = other.handle_;
            other.handle_ = 0;
        }
        return *this;
    }

    static Result<App> create(Api api, const VeylAppDesc* desc = nullptr) noexcept {
        if (!api.valid()) {
            return Result<App>::err(VEYL_INVALID_ARGUMENT);
        }
        VeylApp h = 0;
        const VeylStatus st = api.eng->app_create(desc, &h);
        if (st != VEYL_OK) {
            return Result<App>::err(st);
        }
        return Result<App>::ok(App(api, h));
    }

    void reset() noexcept {
        if (handle_ != 0 && api_.eng != nullptr && api_.eng->handle_release != nullptr) {
            (void)api_.eng->handle_release(handle_);
        }
        handle_ = 0;
    }

    Result<uint32_t> pump(uint32_t timeout_ms = 0) const noexcept {
        uint32_t flags = 0;
        const VeylStatus st = api_.eng->app_pump(handle_, timeout_ms, &flags);
        if (st != VEYL_OK) {
            return Result<uint32_t>::err(st);
        }
        return Result<uint32_t>::ok(flags);
    }

    Result<void> quit() const noexcept {
        const VeylStatus st = api_.eng->app_quit(handle_);
        return st == VEYL_OK ? Result<void>::ok() : Result<void>::err(st);
    }

    Result<VeylWaitSource> wait_source() const noexcept {
        VeylWaitSource src{};
        src.struct_size = sizeof(VeylWaitSource);
        const VeylStatus st = api_.eng->app_wait_source(handle_, &src);
        if (st != VEYL_OK) {
            return Result<VeylWaitSource>::err(st);
        }
        return Result<VeylWaitSource>::ok(src);
    }

    Result<Poster> create_poster() const noexcept {
        VeylPoster p = 0;
        const VeylStatus st = api_.eng->poster_create(handle_, &p);
        if (st != VEYL_OK) {
            return Result<Poster>::err(st);
        }
        return Result<Poster>::ok(Poster(api_, p));
    }

    Result<Plugin> register_plugin(std::string_view qname, const VeylPluginDesc& desc) const noexcept {
        if (!api_.valid() || api_.fw->header.struct_size < sizeof(VeylFrameworkApi) || api_.fw->plugin_register == nullptr) {
            return Result<Plugin>::err(VEYL_VERSION_UNSUPPORTED);
        }
        VeylPlugin p = 0;
        const VeylStatus st = api_.fw->plugin_register(handle_, detail::to_veyl_str(qname), &desc, &p);
        if (st != VEYL_OK) {
            return Result<Plugin>::err(st);
        }
        return Result<Plugin>::ok(Plugin(api_, p));
    }

    Result<Batch> begin_batch() const noexcept {
        const VeylStatus st = api_.fw->batch_begin(handle_);
        if (st != VEYL_OK) {
            return Result<Batch>::err(st);
        }
        return Result<Batch>::ok(Batch(api_, handle_));
    }

    Result<std::pair<VeylDiag, std::string>> diagnostic(uint64_t serial_or_0 = 0) const {
        VeylDiag diag{};
        diag.struct_size = sizeof(VeylDiag);
        size_t needed = 0;
        VeylStatus st = api_.eng->diag_get(serial_or_0, &diag, nullptr, 0, &needed);
        if (st == VEYL_OK && needed == 0) {
            return Result<std::pair<VeylDiag, std::string>>::ok({ diag, std::string{} });
        }
        if (st != VEYL_BUFFER_TOO_SMALL && st != VEYL_OK) {
            return Result<std::pair<VeylDiag, std::string>>::err(st);
        }
        std::string buf(needed, '\0');
        st = api_.eng->diag_get(serial_or_0, &diag, buf.data(), buf.size(), &needed);
        if (st != VEYL_OK) {
            return Result<std::pair<VeylDiag, std::string>>::err(st);
        }
        buf.resize(needed);
        return Result<std::pair<VeylDiag, std::string>>::ok({ diag, std::move(buf) });
    }

    const Api& api() const noexcept { return api_; }
    VeylApp handle() const noexcept { return handle_; }
    explicit operator bool() const noexcept { return handle_ != 0; }

private:
    Api api_{};
    VeylApp handle_ = 0;
};

class Window final {
public:
    Window() noexcept = default;
    Window(Api api, VeylWindow h) noexcept : api_(api), handle_(h) {}
    ~Window() { reset(); }

    Window(const Window&) = delete;
    Window& operator=(const Window&) = delete;

    Window(Window&& other) noexcept : api_(other.api_), handle_(other.handle_) {
        other.handle_ = 0;
    }

    Window& operator=(Window&& other) noexcept {
        if (this != &other) {
            reset();
            api_ = other.api_;
            handle_ = other.handle_;
            other.handle_ = 0;
        }
        return *this;
    }

    static Result<Window> create(const App& app, const VeylWindowDesc* desc = nullptr) noexcept {
        VeylWindow h = 0;
        const VeylStatus st = app.api().eng->window_create(app.handle(), desc, &h);
        if (st != VEYL_OK) {
            return Result<Window>::err(st);
        }
        return Result<Window>::ok(Window(app.api(), h));
    }

    void reset() noexcept {
        if (handle_ != 0 && api_.eng != nullptr && api_.eng->handle_release != nullptr) {
            (void)api_.eng->handle_release(handle_);
        }
        handle_ = 0;
    }

    const Api& api() const noexcept { return api_; }
    VeylWindow handle() const noexcept { return handle_; }
    explicit operator bool() const noexcept { return handle_ != 0; }

private:
    Api api_{};
    VeylWindow handle_ = 0;
};

class Component final {
public:
    Component() noexcept = default;
    Component(Api api, VeylComponent h) noexcept : api_(api), handle_(h) {}
    ~Component() { reset(); }

    Component(const Component&) = delete;
    Component& operator=(const Component&) = delete;

    Component(Component&& other) noexcept : api_(other.api_), handle_(other.handle_) {
        other.handle_ = 0;
    }

    Component& operator=(Component&& other) noexcept {
        if (this != &other) {
            reset();
            api_ = other.api_;
            handle_ = other.handle_;
            other.handle_ = 0;
        }
        return *this;
    }

    void reset() noexcept {
        if (handle_ != 0 && api_.eng != nullptr && api_.eng->handle_release != nullptr) {
            (void)api_.eng->handle_release(handle_);
        }
        handle_ = 0;
    }

    const Api& api() const noexcept { return api_; }
    VeylComponent handle() const noexcept { return handle_; }
    explicit operator bool() const noexcept { return handle_ != 0; }

private:
    Api api_{};
    VeylComponent handle_ = 0;
};

class Bundle final {
public:
    Bundle() noexcept = default;
    Bundle(Api api, VeylBundle h) noexcept : api_(api), handle_(h) {}
    ~Bundle() { reset(); }

    Bundle(const Bundle&) = delete;
    Bundle& operator=(const Bundle&) = delete;

    Bundle(Bundle&& other) noexcept : api_(other.api_), handle_(other.handle_) {
        other.handle_ = 0;
    }

    Bundle& operator=(Bundle&& other) noexcept {
        if (this != &other) {
            reset();
            api_ = other.api_;
            handle_ = other.handle_;
            other.handle_ = 0;
        }
        return *this;
    }

    static Result<Bundle> load(const App& app, const uint8_t* data, size_t len) noexcept {
        VeylBundle h = 0;
        const VeylBytes bytes{ data, len };
        const VeylStatus st = app.api().fw->bundle_load(app.handle(), bytes, &h);
        if (st != VEYL_OK) {
            return Result<Bundle>::err(st);
        }
        return Result<Bundle>::ok(Bundle(app.api(), h));
    }

    Result<Component> find_component(std::string_view qname, uint64_t interface_hash = 0) const noexcept {
        VeylComponent comp = 0;
        const VeylStatus st = api_.fw->component_find(
            handle_,
            detail::to_veyl_str(qname),
            interface_hash,
            &comp
        );
        if (st != VEYL_OK) {
            return Result<Component>::err(st);
        }
        return Result<Component>::ok(Component(api_, comp));
    }

    void reset() noexcept {
        if (handle_ != 0 && api_.eng != nullptr && api_.eng->handle_release != nullptr) {
            (void)api_.eng->handle_release(handle_);
        }
        handle_ = 0;
    }

    const Api& api() const noexcept { return api_; }
    VeylBundle handle() const noexcept { return handle_; }
    explicit operator bool() const noexcept { return handle_ != 0; }

private:
    Api api_{};
    VeylBundle handle_ = 0;
};

// Cell strings point into bytes. Moving the vectors transfers their storage
// together. Copying would leave pointers referencing the original object.
struct Cells final {
    VeylRangeInfo info{};
    std::vector<VeylValue> values;
    std::vector<char> bytes;
    Cells() = default;
    Cells(const Cells&) = delete;
    Cells& operator=(const Cells&) = delete;
    Cells(Cells&&) noexcept = default;
    Cells& operator=(Cells&&) noexcept = default;
};

class Instance final {
public:
    Instance() noexcept = default;
    Instance(Api api, VeylInstance h) noexcept : api_(api), handle_(h) {}
    ~Instance() { reset(); }

    Instance(const Instance&) = delete;
    Instance& operator=(const Instance&) = delete;

    Instance(Instance&& other) noexcept : api_(other.api_), handle_(other.handle_) {
        other.handle_ = 0;
    }

    Instance& operator=(Instance&& other) noexcept {
        if (this != &other) {
            reset();
            api_ = other.api_;
            handle_ = other.handle_;
            other.handle_ = 0;
        }
        return *this;
    }

    static Result<Instance> mount(
        const Window& window,
        const Component& comp,
        const VeylMountDesc* desc = nullptr
    ) noexcept {
        VeylInstance inst = 0;
        const VeylStatus st = window.api().fw->mount(window.handle(), comp.handle(), desc, &inst);
        if (st != VEYL_OK) {
            return Result<Instance>::err(st);
        }
        return Result<Instance>::ok(Instance(window.api(), inst));
    }

    void reset() noexcept {
        if (handle_ != 0 && api_.eng != nullptr && api_.eng->handle_release != nullptr) {
            (void)api_.eng->handle_release(handle_);
        }
        handle_ = 0;
    }

    Result<void> activate(std::string_view label) const noexcept {
        if (!api_.debug || !api_.debug->activate) return Result<void>::err(VEYL_UNSUPPORTED);
        const VeylStatus st = api_.debug->activate(handle_, detail::to_veyl_str(label));
        return st == VEYL_OK ? Result<void>::ok() : Result<void>::err(st);
    }

    bool supports_data_1_1() const noexcept {
        return api_.data && api_.data->header.struct_size >= sizeof(VeylDataApi)
            && api_.data->header.minor >= 1;
    }

    Result<void> set_value(uint32_t slot, const VeylValueDesc& desc, uint64_t* rev = nullptr) const noexcept {
        if (!supports_data_1_1() || !api_.data->set_value) return Result<void>::err(VEYL_UNSUPPORTED);
        const auto st = api_.data->set_value(handle_, slot, &desc, rev);
        return st == VEYL_OK ? Result<void>::ok() : Result<void>::err(st);
    }

    Result<void> patch(uint32_t slot, const VeylPatchDesc& desc, uint64_t* rev = nullptr) const noexcept {
        if (!supports_data_1_1() || !api_.data->patch) return Result<void>::err(VEYL_UNSUPPORTED);
        const auto st = api_.data->patch(handle_, slot, &desc, rev);
        return st == VEYL_OK ? Result<void>::ok() : Result<void>::err(st);
    }

    Result<void> read_range(uint32_t slot, const VeylRangeDesc& desc, VeylRangeInfo* info) const noexcept {
        if (!supports_data_1_1() || !api_.data->read_range) return Result<void>::err(VEYL_UNSUPPORTED);
        const auto st = api_.data->read_range(handle_, slot, &desc, info);
        return st == VEYL_OK ? Result<void>::ok() : Result<void>::err(st);
    }

    Result<Cells> read_cells(uint32_t slot, uint64_t hash, uint32_t width,
                             size_t first, size_t count, uint64_t expected = 0) const {
        Cells cells;
        cells.info.struct_size = sizeof(VeylRangeInfo);
        VeylRangeDesc range{sizeof(VeylRangeDesc), width, hash, expected, first, count,
                            nullptr, 0, nullptr, 0};
        auto result = read_range(slot, range, &cells.info);
        if (result.status() == VEYL_BUFFER_TOO_SMALL) {
            range.expected_revision = cells.info.revision;
            cells.values.resize(cells.info.value_count);
            cells.bytes.resize(cells.info.byte_count);
            range.values = cells.values.data();
            range.value_capacity = cells.values.size();
            range.bytes = cells.bytes.data();
            range.byte_capacity = cells.bytes.size();
            result = read_range(slot, range, &cells.info);
        }
        if (!result) return Result<Cells>::err(result.status());
        return Result<Cells>::ok(std::move(cells));
    }

    Result<void> set_list(uint32_t slot, const VeylListDesc& rows, uint64_t* out_rev = nullptr) const noexcept {
        if (!api_.data || !api_.data->set_list) return Result<void>::err(VEYL_UNSUPPORTED);
        const VeylStatus st = api_.data->set_list(handle_, slot, &rows, out_rev);
        return st == VEYL_OK ? Result<void>::ok() : Result<void>::err(st);
    }

    Result<void> set_bool(uint32_t slot, bool value, uint64_t* out_rev = nullptr) const noexcept {
        const VeylStatus st = api_.fw->set_bool(handle_, slot, value ? 1u : 0u, out_rev);
        return st == VEYL_OK ? Result<void>::ok() : Result<void>::err(st);
    }

    Result<bool> get_bool(uint32_t slot, uint64_t* out_rev = nullptr) const noexcept {
        uint8_t v = 0;
        const VeylStatus st = api_.fw->get_bool(handle_, slot, &v, out_rev);
        if (st != VEYL_OK) {
            return Result<bool>::err(st);
        }
        return Result<bool>::ok(v != 0);
    }

    Result<void> set_i64(uint32_t slot, int64_t value, uint64_t* out_rev = nullptr) const noexcept {
        const VeylStatus st = api_.fw->set_i64(handle_, slot, value, out_rev);
        return st == VEYL_OK ? Result<void>::ok() : Result<void>::err(st);
    }

    Result<int64_t> get_i64(uint32_t slot, uint64_t* out_rev = nullptr) const noexcept {
        int64_t v = 0;
        const VeylStatus st = api_.fw->get_i64(handle_, slot, &v, out_rev);
        if (st != VEYL_OK) {
            return Result<int64_t>::err(st);
        }
        return Result<int64_t>::ok(v);
    }

    Result<void> set_f64(uint32_t slot, double value, uint64_t* out_rev = nullptr) const noexcept {
        const VeylStatus st = api_.fw->set_f64(handle_, slot, value, out_rev);
        return st == VEYL_OK ? Result<void>::ok() : Result<void>::err(st);
    }

    Result<double> get_f64(uint32_t slot, uint64_t* out_rev = nullptr) const noexcept {
        double v = 0.0;
        const VeylStatus st = api_.fw->get_f64(handle_, slot, &v, out_rev);
        if (st != VEYL_OK) {
            return Result<double>::err(st);
        }
        return Result<double>::ok(v);
    }

    Result<void> set_string(uint32_t slot, std::string_view value, uint64_t* out_rev = nullptr) const noexcept {
        const VeylStatus st = api_.fw->set_string(handle_, slot, detail::to_veyl_str(value), out_rev);
        return st == VEYL_OK ? Result<void>::ok() : Result<void>::err(st);
    }

    Result<std::string> get_string(uint32_t slot, uint64_t* out_rev = nullptr) const {
        size_t needed = 0;
        VeylStatus st = api_.fw->get_string(handle_, slot, nullptr, 0, &needed, out_rev);
        if (st == VEYL_OK && needed == 0) {
            return Result<std::string>::ok(std::string{});
        }
        if (st != VEYL_BUFFER_TOO_SMALL && st != VEYL_OK) {
            return Result<std::string>::err(st);
        }
        std::string buf(needed, '\0');
        st = api_.fw->get_string(handle_, slot, buf.data(), buf.size(), &needed, out_rev);
        if (st != VEYL_OK) {
            return Result<std::string>::err(st);
        }
        buf.resize(needed);
        return Result<std::string>::ok(std::move(buf));
    }

    Result<Subscription> on(uint32_t event_id, std::function<void(const VeylEvent&)> cb) const {
        if (!cb) {
            return Result<Subscription>::err(VEYL_INVALID_ARGUMENT);
        }
        auto state = std::make_unique<detail::CallbackState>(detail::CallbackState{ std::move(cb) });
        VeylCallback desc{};
        desc.struct_size = sizeof(VeylCallback);
        desc.reserved = 0;
        desc.fn = &detail::CallbackState::invoke;
        desc.ud1 = state.get();
        desc.ud2 = nullptr;
        desc.drop = &detail::CallbackState::drop;
        VeylSub sub = 0;
        const VeylStatus st = api_.fw->on(handle_, event_id, &desc, &sub);
        if (st == VEYL_OK) {
            state.release();
            return Result<Subscription>::ok(Subscription(api_, sub));
        }
        return Result<Subscription>::err(st);
    }

    Result<Subscription> on_change(uint32_t slot, std::function<void(const VeylEvent&)> cb) const {
        if (!cb) {
            return Result<Subscription>::err(VEYL_INVALID_ARGUMENT);
        }
        auto state = std::make_unique<detail::CallbackState>(detail::CallbackState{ std::move(cb) });
        VeylCallback desc{};
        desc.struct_size = sizeof(VeylCallback);
        desc.reserved = 0;
        desc.fn = &detail::CallbackState::invoke;
        desc.ud1 = state.get();
        desc.ud2 = nullptr;
        desc.drop = &detail::CallbackState::drop;
        VeylSub sub = 0;
        const VeylStatus st = api_.fw->on_change(handle_, slot, &desc, &sub);
        if (st == VEYL_OK) {
            state.release();
            return Result<Subscription>::ok(Subscription(api_, sub));
        }
        return Result<Subscription>::err(st);
    }

    Result<void> set_theme(uint32_t theme_index, uint8_t mode_bits = 0) const noexcept {
        const VeylStatus st = api_.fw->set_theme(handle_, theme_index, mode_bits);
        return st == VEYL_OK ? Result<void>::ok() : Result<void>::err(st);
    }

    const Api& api() const noexcept { return api_; }
    VeylInstance handle() const noexcept { return handle_; }
    explicit operator bool() const noexcept { return handle_ != 0; }

private:
    Api api_{};
    VeylInstance handle_ = 0;
};

} // namespace veyl

#endif // VEYL_CPP_VENEER_HPP
