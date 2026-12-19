#include "parent.hpp"

#include <cassert>
#include <fstream>
#include <iterator>

static void exercise(const VeylDebugApi& debug) {
    std::ifstream file("parent.uib", std::ios::binary);
    assert(file);
    std::vector<uint8_t> bytes(std::istreambuf_iterator<char>(file), {});
    auto api = veyl::Api::discover();
    assert(api);
    auto app = veyl::App::create(api.value());
    assert(app);
    auto win = veyl::Window::create(app.value());
    auto bundle = veyl::Bundle::load(app.value(), bytes.data(), bytes.size());
    assert(win && bundle);
    auto mounted = demo::Parent::mount(win.value(), bundle.value());
    assert(mounted);
    auto& parent = mounted.value();
    uint64_t rev = 0;
    demo::types::User row{701, {}, demo::types::Role::guest, "First"};
    assert(parent.set_user(row, 1, &rev) && rev == 2);
    assert(parent.clear_user(rev, &rev) && rev == 3);
    auto value = parent.get_user();
    assert(value && !value.value());
    assert(parent.set_users({row}, &rev) && rev == 2);
    row.email = "user@example.org";
    row.role = demo::types::Role::editor;
    row.label = "Display";
    assert(parent.upsert_users(row, 1).status() == VEYL_MODEL_INCONSISTENT);
    assert(parent.upsert_users(row, 2, &rev) && rev == 3);
    auto page = parent.read_users(0, 1, nullptr, nullptr, rev);
    assert(page && page.value().size() == 1);
    auto& got = page.value().front();
    assert(got.id == 701 && got.email == row.email && got.role == row.role);
    int calls = 0;
    std::string label;
    auto sub = parent.on_navigated_typed([&](auto args) {
        assert(args && args.value().id == 701 && args.value().role == demo::types::Role::editor);
        label = args.value().label;
        ++calls;
    });
    assert(sub && parent.raw().activate("Display"));
    auto selected = parent.get_selected();
    assert(selected && selected.value() == 701 && !calls);
    assert(app.value().pump() && calls == 1 && label == "Display");
    sub.value().reset();
    assert(parent.raw().activate("Display") && app.value().pump() && calls == 1);
    assert(parent.remove_users(701, rev, &rev) && rev == 4);
    assert(debug.activate(parent.raw().handle(), {"Display", 7}) == VEYL_NOT_FOUND);
    assert(api.value().fw->unmount(parent.raw().handle()) == VEYL_OK);
    assert(parent.read_users(0, 1).status() == VEYL_STALE_HANDLE);
}

int main() {
    const void* raw = nullptr;
    assert(veyl_get_api(VEYL_API_DEBUG, 1, sizeof(VeylDebugApi), &raw) == VEYL_OK && raw);
    const auto& debug = *static_cast<const VeylDebugApi*>(raw);
    exercise(debug);
    uint64_t live = 1;
    assert(debug.live_handle_count(&live) == VEYL_OK && !live);
}
