#include <cassert>
#include <cstdint>
#include <cstring>
#include <stdexcept>
#include <string>
#include <type_traits>
#include <utility>

#include "veyl/veyl.h"
#include "veyl/veyl_framework.h"
#include "veyl.hpp"
#include "demo_counter.veyl.hpp"

namespace {

template <typename T, typename = void>
struct has_set_label : std::false_type {};

template <typename T>
struct has_set_label<T, std::void_t<decltype(std::declval<T&>().set_label(std::declval<std::string_view>()))>>
    : std::true_type {};

template <typename T, typename = void>
struct has_set_count : std::false_type {};

template <typename T>
struct has_set_count<T, std::void_t<decltype(std::declval<T&>().set_count(int64_t{0}))>>
    : std::true_type {};

template <typename T, typename = void>
struct has_get_label : std::false_type {};

template <typename T>
struct has_get_label<T, std::void_t<decltype(std::declval<const T&>().get_label())>>
    : std::true_type {};

static_assert(!has_set_label<demo::Counter>::value, "derived slot MUST NOT have set_label");
static_assert(has_set_count<demo::Counter>::value, "state slot MUST have set_count");
static_assert(has_get_label<demo::Counter>::value, "derived slot MUST have get_label");

struct MockState {
    int live_handles = 0;
    VeylPlugin attached = 0;
    int64_t count = 0;
    uint8_t enabled = 1;
    double ratio = 1.5;
    std::string label = "Count: 0";
    uint64_t last_hash = 0;
    VeylCallback sub_cb{};
    bool sub_active = false;
    int sub_drops = 0;
    VeylStatus last_cb_status = VEYL_OK;
    int batch_commits = 0;
    int batch_aborts = 0;
    VeylHandle next_h = 100;
};

MockState g_mock;

const char* mock_status_name(VeylStatus s) {
    return s == VEYL_OK ? "OK" : "ERR";
}

VeylStatus mock_handle_release(VeylHandle h) {
    if (h == 0) return VEYL_STALE_HANDLE;
    if (h == g_mock.attached) return VEYL_BUSY;
    g_mock.live_handles -= 1;
    return VEYL_OK;
}

VeylStatus mock_handle_clone(VeylHandle h, VeylHandle* out_c) {
    if (h == 0 || out_c == nullptr) return VEYL_INVALID_ARGUMENT;
    *out_c = ++g_mock.next_h;
    g_mock.live_handles += 1;
    return VEYL_OK;
}

VeylStatus mock_diag_get(uint64_t, VeylDiag*, char*, size_t, size_t*) {
    return VEYL_NOT_FOUND;
}

VeylStatus mock_app_create(const VeylAppDesc*, VeylApp* out_app) {
    *out_app = ++g_mock.next_h;
    g_mock.live_handles += 1;
    return VEYL_OK;
}

VeylStatus mock_app_pump(VeylApp, uint32_t, uint32_t* out_flags) {
    if (out_flags) *out_flags = 0;
    if (g_mock.sub_active && g_mock.sub_cb.fn != nullptr) {
        VeylEvent ev{};
        ev.struct_size = sizeof(VeylEvent);
        ev.event_id = 0;
        ev.slot = 0;
        g_mock.last_cb_status = g_mock.sub_cb.fn(g_mock.sub_cb.ud1, g_mock.sub_cb.ud2, &ev);
    }
    return VEYL_OK;
}

VeylStatus mock_app_quit(VeylApp) { return VEYL_OK; }
VeylStatus mock_app_wait_source(VeylApp, VeylWaitSource* out_s) {
    out_s->struct_size = sizeof(VeylWaitSource);
    out_s->deadline_ms = 0xFFFFFFFFu;
    return VEYL_OK;
}

VeylStatus mock_window_create(VeylApp, const VeylWindowDesc*, VeylWindow* out_win) {
    *out_win = ++g_mock.next_h;
    g_mock.live_handles += 1;
    return VEYL_OK;
}

VeylStatus mock_window_close(VeylWindow h) { return mock_handle_release(h); }
VeylStatus mock_poster_create(VeylApp, VeylPoster* out_p) { *out_p = ++g_mock.next_h; return VEYL_OK; }
VeylStatus mock_post(VeylPoster, VeylPostFn fn, void* ud1, void* ud2, VeylDropFn drop) {
    if (fn) fn(ud1, ud2);
    if (drop) drop(ud1, ud2);
    return VEYL_OK;
}
VeylStatus mock_poster_release(VeylPoster) { return VEYL_OK; }
VeylStatus mock_debug_a11y_dump(VeylWindow, uint32_t, char*, size_t, size_t*) { return VEYL_OK; }

VeylStatus mock_bundle_load(VeylApp, VeylBytes, VeylBundle* out_b) {
    *out_b = ++g_mock.next_h;
    g_mock.live_handles += 1;
    return VEYL_OK;
}

VeylStatus mock_bundle_reload(VeylApp, VeylBundle, VeylBytes, uint32_t, VeylReloadReport*) { return VEYL_OK; }

VeylStatus mock_component_find(VeylBundle, VeylStr, uint64_t hash, VeylComponent* out_c) {
    g_mock.last_hash = hash;
    *out_c = ++g_mock.next_h;
    g_mock.live_handles += 1;
    return VEYL_OK;
}

VeylStatus mock_mount(VeylWindow, VeylComponent, const VeylMountDesc*, VeylInstance* out_i) {
    *out_i = ++g_mock.next_h;
    g_mock.live_handles += 1;
    return VEYL_OK;
}

VeylStatus mock_unmount(VeylInstance h) { return mock_handle_release(h); }
VeylStatus mock_batch_begin(VeylApp) { return VEYL_OK; }
VeylStatus mock_batch_commit(VeylApp) { g_mock.batch_commits += 1; return VEYL_OK; }
VeylStatus mock_batch_abort(VeylApp) { g_mock.batch_aborts += 1; return VEYL_OK; }

VeylStatus mock_set_bool(VeylInstance, uint32_t, uint8_t v, uint64_t*) { g_mock.enabled = v; return VEYL_OK; }
VeylStatus mock_get_bool(VeylInstance, uint32_t, uint8_t* out_v, uint64_t*) { *out_v = g_mock.enabled; return VEYL_OK; }
VeylStatus mock_set_i64(VeylInstance, uint32_t, int64_t v, uint64_t*) {
    g_mock.count = v;
    g_mock.label = "Count: " + std::to_string(v) + " (long resized buffer payload test)";
    return VEYL_OK;
}
VeylStatus mock_get_i64(VeylInstance, uint32_t, int64_t* out_v, uint64_t*) { *out_v = g_mock.count; return VEYL_OK; }
VeylStatus mock_set_f64(VeylInstance, uint32_t, double v, uint64_t*) { g_mock.ratio = v; return VEYL_OK; }
VeylStatus mock_get_f64(VeylInstance, uint32_t, double* out_v, uint64_t*) { *out_v = g_mock.ratio; return VEYL_OK; }
VeylStatus mock_set_string(VeylInstance, uint32_t, VeylStr, uint64_t*) { return VEYL_READ_ONLY; }

VeylStatus mock_get_string(VeylInstance, uint32_t, char* buf, size_t cap, size_t* out_len, uint64_t*) {
    const size_t n = g_mock.label.size();
    if (out_len) *out_len = n;
    if (cap < n) return VEYL_BUFFER_TOO_SMALL;
    if (n > 0 && buf != nullptr) {
        std::memcpy(buf, g_mock.label.data(), n);
    }
    return VEYL_OK;
}

VeylStatus mock_on(VeylInstance, uint32_t, const VeylCallback* cb, VeylSub* out_s) {
    if (cb == nullptr) return VEYL_INVALID_ARGUMENT;
    g_mock.sub_cb = *cb;
    g_mock.sub_active = true;
    *out_s = ++g_mock.next_h;
    return VEYL_OK;
}

VeylStatus mock_on_change(VeylInstance inst, uint32_t slot, const VeylCallback* cb, VeylSub* out_s) {
    return mock_on(inst, slot, cb, out_s);
}

VeylStatus mock_off(VeylSub) {
    if (g_mock.sub_active) {
        g_mock.sub_active = false;
        if (g_mock.sub_cb.drop) {
            g_mock.sub_cb.drop(g_mock.sub_cb.ud1, g_mock.sub_cb.ud2);
            g_mock.sub_drops += 1;
        }
    }
    return VEYL_OK;
}

VeylStatus mock_set_theme(VeylInstance, uint32_t, uint8_t) { return VEYL_OK; }
VeylStatus mock_plugin_register(VeylApp, VeylStr, const VeylPluginDesc*, VeylPlugin* out_p) {
    if (out_p) { *out_p = ++g_mock.next_h; g_mock.live_handles += 1; }
    return VEYL_OK;
}

const VeylEngineApi kMockEng{
    { sizeof(VeylEngineApi), VEYL_ENGINE_ABI_MAJOR, VEYL_ENGINE_ABI_MINOR, 0, VEYL_CAP_PREVIEW },
    mock_status_name,
    mock_handle_release,
    mock_handle_clone,
    mock_diag_get,
    mock_app_create,
    mock_app_pump,
    mock_app_quit,
    mock_app_wait_source,
    mock_window_create,
    mock_window_close,
    mock_poster_create,
    mock_post,
    mock_poster_release,
    mock_debug_a11y_dump
};

const VeylFrameworkApi kMockFw{
    { sizeof(VeylFrameworkApi), VEYL_FRAMEWORK_ABI_MAJOR, VEYL_FRAMEWORK_ABI_MINOR, 0, VEYL_CAP_PREVIEW },
    mock_bundle_load,
    mock_bundle_reload,
    mock_component_find,
    mock_mount,
    mock_unmount,
    mock_batch_begin,
    mock_batch_commit,
    mock_batch_abort,
    mock_set_bool,
    mock_get_bool,
    mock_set_i64,
    mock_get_i64,
    mock_set_f64,
    mock_get_f64,
    mock_set_string,
    mock_get_string,
    mock_on,
    mock_on_change,
    mock_off,
    mock_set_theme,
    mock_plugin_register
};

VeylStatus mock_veyl_get_api(uint32_t api, uint32_t major, uint32_t caller_size, const void** out) {
    (void)major;
    (void)caller_size;
    if (out == nullptr) return VEYL_INVALID_ARGUMENT;
    if (api == VEYL_API_ENGINE) { *out = &kMockEng; return VEYL_OK; }
    if (api == VEYL_API_FRAMEWORK) { *out = &kMockFw; return VEYL_OK; }
    return VEYL_NOT_FOUND;
}

} // namespace

int main() {
    {
        auto api_res = veyl::Api::discover(&mock_veyl_get_api);
        assert(api_res.is_ok());
        const auto api = api_res.value();

        auto app = veyl::App::create(api).take();
        VeylPluginDesc desc{};
        desc.struct_size = sizeof(desc);
        desc.abi_version = 1;
        auto plugin = app.register_plugin("ui.one", desc).take();
        g_mock.attached = plugin.handle();
        if (plugin.reset().status() != VEYL_BUSY) return 30;
        if (plugin.handle() != g_mock.attached) return 31;
        auto replacement = app.register_plugin("ui.two", desc).take();
        const auto other = replacement.handle();
        plugin = std::move(replacement);
        if (plugin.handle() != g_mock.attached || replacement.handle() != other) return 32;
        // Model unmount before retry or destruction.
        g_mock.attached = 0;
        if (!plugin.reset().is_ok() || !plugin.reset().is_ok()) return 35;
        if (plugin) return 33;
        plugin = std::move(replacement);
        if (plugin.handle() != other || replacement) return 34;

        auto win = veyl::Window::create(app).take();
        const uint8_t dummy[4] = { 1, 2, 3, 4 };
        auto bun = veyl::Bundle::load(app, dummy, sizeof(dummy)).take();
        auto comp = demo::Counter::find(bun).take();
        assert(g_mock.last_hash == demo::Counter::kInterfaceHash);

        auto c1 = demo::Counter::mount(win, comp).take();
        demo::Counter c2 = std::move(c1); // Move-only ownership transfer

        assert(c2.raw().activate("Missing").status() == VEYL_UNSUPPORTED);
        assert(c2.raw().set_list(0, VeylListDesc{}).status() == VEYL_UNSUPPORTED);
        assert(c2.set_count(42).is_ok());
        assert(c2.get_count().value() == 42);
        auto lbl = c2.get_label();
        assert(lbl.is_ok() && lbl.value().find("Count: 42") == 0);

        // Exception-catching callback trampoline -> VEYL_CALLBACK_FAILED
        auto sub = c2.on_count_change([](const VeylEvent&) {
            throw std::runtime_error("host exception must not cross C ABI");
        }).take();
        assert(app.pump().is_ok());
        assert(g_mock.last_cb_status == VEYL_CALLBACK_FAILED);

        // Batch auto-abort when uncommitted, then explicit commit
        {
            auto b1 = app.begin_batch().take();
            (void)b1;
        }
        assert(g_mock.batch_aborts == 1);
        {
            auto b2 = app.begin_batch().take();
            assert(b2.commit().is_ok());
        }
        assert(g_mock.batch_commits == 1);
        (void)sub;
    }

    // All RAII handles released + callback dropped cleanly
    assert(g_mock.live_handles == 0);
    assert(g_mock.sub_drops == 1);
    return 0;
}
