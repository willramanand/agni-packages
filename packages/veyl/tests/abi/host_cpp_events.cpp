// C++17 consumer of the shipped C tables and header-only veneer. The host
// owns main. The executable links the actual runtime, without an Agni shim.
#include "veyl.hpp"

#include <algorithm>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <vector>

#define REQUIRE(expr) do { if (!(expr)) throw std::runtime_error(#expr); } while (false)

static VeylStr text(std::string_view s) { return {s.data(), s.size()}; }

static void populate(const VeylDataApi& data, const veyl::Instance& parent, uint64_t hash) {
    const auto inst = parent.handle();
    std::vector<VeylValue> cells(14);
    const int64_t ids[] = {11, 25, 80, 106, 202, 309, 701};
    std::string labels[] = {"First", "Next", "Third", "Fourth", "Fifth", "Sixth", "Display"};
    for (size_t i = 0; i < 7; ++i) {
        cells[i * 2].type = VEYL_VALUE_I64;
        cells[i * 2].as.i = ids[i];
        cells[i * 2 + 1].type = VEYL_VALUE_STRING;
        cells[i * 2 + 1].as.s = text(labels[i]);
    }
    VeylListDesc rows{sizeof(VeylListDesc), 2, hash, 7, cells.data(), text("id")};
    uint64_t rev = 0;
    REQUIRE(parent.set_list(1, rows, &rev) && rev == 2);
    // Exercise real keyed reuse. The seventh item now appears first.
    std::rotate(cells.begin(), cells.end() - 2, cells.end());
    REQUIRE(data.set_list(inst, 1, &rows, &rev) == VEYL_OK && rev == 3);
    rows.interface_hash ^= 1;
    REQUIRE(data.set_list(inst, 1, &rows, nullptr) == VEYL_SCHEMA_MISMATCH);
    rows.interface_hash = hash;
    rows.key = text("label");
    REQUIRE(data.set_list(inst, 1, &rows, nullptr) == VEYL_SCHEMA_MISMATCH);
    rows.key = text("id");
    rows.field_count = 1;
    REQUIRE(data.set_list(inst, 1, &rows, nullptr) == VEYL_SCHEMA_MISMATCH);
    rows.field_count = 2;
    rows.row_count = SIZE_MAX;
    REQUIRE(data.set_list(inst, 1, &rows, nullptr) == VEYL_BUDGET_EXHAUSTED);
    rows.row_count = 7;
    cells[2].as.i = 701;
    REQUIRE(data.set_list(inst, 1, &rows, nullptr) == VEYL_DUPLICATE_KEY);
    cells[2].as.i = ids[0];
    cells[1].type = VEYL_VALUE_NONE;
    REQUIRE(data.set_list(inst, 1, &rows, nullptr) == VEYL_TYPE_MISMATCH);
    cells[1].type = VEYL_VALUE_STRING;
    cells[1].as.s = text("\xff");
    REQUIRE(data.set_list(inst, 1, &rows, nullptr) == VEYL_INVALID_UTF8);
    cells[1].as.s = text(labels[6]);
    REQUIRE(data.set_list(inst, 1, &rows, &rev) == VEYL_OK && rev == 3);
    labels[6][0] = 'X'; // No C++ storage may be retained.
}

static void exercise(const VeylDebugApi& debug, const VeylDataApi& data,
                     const std::vector<uint8_t>& uib, uint64_t hash, std::string_view fixture) {
    auto discovery = veyl::Api::discover();
    REQUIRE(discovery);
    const auto api = discovery.value();
    auto made = veyl::App::create(api);
    REQUIRE(made);
    auto app = std::move(made).take();
    auto window = veyl::Window::create(app);
    REQUIRE(window);
    auto bundle = veyl::Bundle::load(app, uib.data(), uib.size());
    REQUIRE(bundle);
    REQUIRE(bundle.value().find_component("demo.Parent", hash ^ 1).status() == VEYL_SCHEMA_MISMATCH);
    auto component = bundle.value().find_component("demo.Parent", hash);
    REQUIRE(component);
    auto mounted = veyl::Instance::mount(window.value(), component.value());
    REQUIRE(mounted);
    auto parent = std::move(mounted).take();
    const auto instance = parent.handle();
    const bool keyed = fixture == "keyed";
    const bool roles = fixture == "roles";
    const char* label = roles ? "Editor" : "Display";
    const int64_t expected = roles ? 2 : (keyed ? 701 : 42);
    if (keyed) {
        REQUIRE(debug.activate(instance, text("Display")) == VEYL_NOT_FOUND);
        populate(data, parent, hash);
    }
    uint64_t revision = 0;
    auto initial = parent.get_i64(0, &revision);
    REQUIRE(initial && initial.value() == (roles ? -7 : 0) && revision == 1);
    int changes = 0, calls = 0;
    bool delivered = false;
    auto change = parent.on_change(0, [&](const VeylEvent& e) {
        ++changes;
        REQUIRE(e.instance == instance && e.slot == 0 && e.origin == VEYL_ORIGIN_USER);
        REQUIRE(e.revision == 2 && e.arg_count == 0 && !e.args);
    });
    REQUIRE(change);
    auto sub = parent.on(0, [&](const VeylEvent& e) {
        ++calls;
        REQUIRE(e.struct_size >= sizeof(VeylEvent) && e.instance == instance && e.event_id == 0);
        REQUIRE(e.origin == VEYL_ORIGIN_USER && e.slot == UINT32_MAX && e.revision == 2);
        REQUIRE(e.arg_count == 1 && e.args && e.args[0].type == VEYL_VALUE_I64);
        REQUIRE(e.args[0].as.i == expected);
        auto selected = parent.get_i64(0, &revision);
        REQUIRE(selected && selected.value() == expected && revision == 2 && changes == 1);
        REQUIRE(debug.activate(instance, text(label)) == VEYL_REENTRANT);
        delivered = true;
    });
    REQUIRE(sub);
    if (roles) {
        // Invalid tags must not mutate the slot, advance its revision or queue
        // a callback. A valid low word cannot authorize narrowing from i64.
        REQUIRE(parent.set_i64(0, 0).status() == VEYL_TYPE_MISMATCH);
        REQUIRE(parent.set_i64(0, (INT64_C(1) << 32) + 2).status() == VEYL_TYPE_MISMATCH);
        auto unchanged = parent.get_i64(0, &revision);
        REQUIRE(unchanged && unchanged.value() == -7 && revision == 1);
        REQUIRE(app.pump() && changes == 0 && calls == 0);
    }
    REQUIRE(debug.activate(instance, text("missing")) == VEYL_NOT_FOUND);
    REQUIRE(parent.activate(label));
    auto committed = parent.get_i64(0, &revision);
    REQUIRE(committed && committed.value() == expected && revision == 2 && calls == 0);
    REQUIRE(app.pump() && app.pump());
    REQUIRE(delivered && changes == 1 && calls == 1);
    if (keyed) {
        // A queued activation whose source is removed must not be delivered.
        REQUIRE(parent.activate(label));
        VeylListDesc empty{sizeof(VeylListDesc), 2, hash, 0, nullptr, text("id")};
        REQUIRE(data.set_list(instance, 1, &empty, nullptr) == VEYL_OK);
        REQUIRE(debug.activate(instance, text("Display")) == VEYL_NOT_FOUND);
        REQUIRE(app.pump() && calls == 1);
    }
    sub.value().reset();
    change.value().reset();
    // Every subscriber observes the same committed state. A failed write
    // rolls back the complete deferred batch, including earlier valid writes.
    const int64_t first = roles ? 20 : 75;
    const int64_t second = roles ? -7 : 76;
    const int64_t last = roles ? 2 : 111;
    int observed = 0;
    bool rejected = false;
    auto writer = parent.on_change(0, [&](const VeylEvent&) {
        REQUIRE(parent.set_i64(0, last));
        if (observed == 0) {
            rejected = parent.set_bool(0, true).status() == VEYL_TYPE_MISMATCH;
        }
    });
    auto reader = parent.on_change(0, [&](const VeylEvent&) {
        auto n = parent.get_i64(0);
        REQUIRE(n && n.value() == (observed == 0 ? first : second));
        ++observed;
    });
    REQUIRE(writer && reader && parent.set_i64(0, first) && app.pump());
    auto after_rollback = parent.get_i64(0);
    REQUIRE(rejected && observed == 1 && after_rollback && after_rollback.value() == first);
    REQUIRE(parent.set_i64(0, second) && app.pump());
    auto after_commit = parent.get_i64(0);
    REQUIRE(observed == 2 && after_commit && after_commit.value() == last);
    writer.value().reset();
    reader.value().reset();
    REQUIRE(app.pump() && observed == 2);
    REQUIRE(api.fw->unmount(instance) == VEYL_OK);
    REQUIRE(debug.activate(instance, text(label)) == VEYL_STALE_HANDLE);
    std::cout << "selected=" << expected << " navigated=" << calls << " revision=" << revision << '\n';
}

int main(int argc, char** argv) try {
    REQUIRE(argc == 4);
    const void* raw = nullptr;
    REQUIRE(veyl_get_api(VEYL_API_DEBUG, 1, 40, &raw) == VEYL_OK && raw);
    const auto* old_prefix = static_cast<const VeylDebugApi*>(raw);
    REQUIRE(old_prefix->header.minor >= 1 && old_prefix->header.struct_size >= sizeof(VeylDebugApi));
    REQUIRE(veyl_get_api(VEYL_API_DEBUG, 1, sizeof(VeylDebugApi) + 1, &raw) == VEYL_VERSION_UNSUPPORTED && !raw);
    REQUIRE(veyl_get_api(VEYL_API_DEBUG, 1, sizeof(VeylDebugApi), &raw) == VEYL_OK && raw == old_prefix);
    const auto& debug = *static_cast<const VeylDebugApi*>(raw);
    REQUIRE(veyl_get_api(VEYL_API_DATA, 2, sizeof(VeylDataApi), &raw) == VEYL_VERSION_UNSUPPORTED && !raw);
    REQUIRE(veyl_get_api(VEYL_API_DATA, 1, sizeof(VeylDataApi), &raw) == VEYL_OK && raw);
    const auto& data = *static_cast<const VeylDataApi*>(raw);
    REQUIRE(data.header.struct_size >= sizeof(VeylDataApi) && data.header.major == 1);
    std::ifstream file(argv[1], std::ios::binary);
    REQUIRE(file);
    std::vector<uint8_t> uib(std::istreambuf_iterator<char>(file), {});
    REQUIRE(!uib.empty());
    const auto hash = std::stoull(argv[2], nullptr, 16);
    const std::string_view fixture = argv[3];
    REQUIRE(fixture == "keyed" || fixture == "fixed" || fixture == "modern" || fixture == "roles");
    exercise(debug, data, uib, hash, fixture);
    uint64_t live = 1;
    REQUIRE(debug.live_handle_count(&live) == VEYL_OK && live == 0);
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
