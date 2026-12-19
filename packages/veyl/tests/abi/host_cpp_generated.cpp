// Compile once per fixture against the published C++ API and generated header.
#include "parent.hpp"

#include <algorithm>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <vector>

#define REQUIRE(expr) do { if (!(expr)) throw std::runtime_error(#expr); } while (false)

#ifdef TEST_DATA
static void exercise(demo::Parent& parent) {
    using demo::types::Role;
    using demo::types::User;
    User first{701, {}, Role::editor, "Display"};
    User other{42, "x@example.org", Role::owner, "Other"};
    uint64_t rev = 0;
    REQUIRE(parent.set_user(first, 1, &rev) && rev == 2);
    REQUIRE(parent.set_user(other, 1).status() == VEYL_MODEL_INCONSISTENT);
    auto user = parent.get_user(&rev, 2);
    REQUIRE(user && !user.value().email && user.value().role == Role::editor);
    REQUIRE(parent.set_maybe(first, 1, &rev) && rev == 2);
    REQUIRE(parent.clear_maybe(2, &rev) && rev == 3);
    auto after = parent.get_maybe(&rev);
    REQUIRE(after && !after.value());
    REQUIRE(parent.set_email(std::string(""), 1, &rev));
    auto email = parent.get_email();
    REQUIRE(email && email.value() && email.value()->empty());
    REQUIRE(parent.set_email(std::nullopt, rev, &rev));
    email = parent.get_email();
    REQUIRE(email && !email.value());
    REQUIRE(parent.set_users({first}, &rev) && rev == 2);
    REQUIRE(parent.upsert_users(other, rev, &rev) && rev == 3);
    size_t total = 0;
    auto page = parent.read_users(1, SIZE_MAX, &total, &rev, 3);
    REQUIRE(page && page.value().size() == 1 && total == 2);
    const auto& second = page.value()[0];
    REQUIRE(second.id == 42 && second.email == "x@example.org" && second.role == Role::owner);
    REQUIRE(parent.upsert_users(second, 3, &rev) && rev == 3);
    REQUIRE(parent.remove_users(701, rev, &rev) && rev == 4);
    REQUIRE(parent.read_users(0, 0, &total) && total == 1);
    REQUIRE(parent.set_history({first, other}));
    auto history = parent.read_history(1, 1);
    REQUIRE(history && history.value().size() == 1 && history.value()[0].id == 42);
}
#else
static void exercise(demo::Parent& parent, veyl::App& app) {
#ifdef TEST_KEYED
    std::vector<demo::types::Tab> tabs{
        {11, "One"}, {25, "Two"}, {80, "Three"}, {106, "Four"},
        {202, "Five"}, {309, "Six"}, {701, "Display"}};
    REQUIRE(parent.set_tabs(tabs));
    std::rotate(tabs.begin(), tabs.end() - 1, tabs.end());
    REQUIRE(parent.set_tabs(tabs));
#endif
#ifdef TEST_ROLES
    const auto expected = demo::types::Role::editor;
    const char* label = "Editor";
#else
    const int64_t expected = EXPECTED;
    const char* label = "Display";
#endif
    int changes = 0, calls = 0;
    bool valid = true;
    auto change = parent.on_selected_change([&](const VeylEvent& e) {
        ++changes;
        valid &= !demo::Parent::decode_event_navigated(e);
    });
    auto sub = parent.on_navigated_typed([&](auto args) {
        ++calls;
#ifdef TEST_ROLES
        valid &= args && args.value().role == expected;
#else
        valid &= args && args.value().id == expected;
#endif
        uint64_t rev = 0;
        auto selected = parent.get_selected(&rev);
        valid &= selected && rev == 2 && selected.value() == expected;
    });
    REQUIRE(change && sub && parent.raw().activate(label));
    REQUIRE(app.pump() && app.pump());
    REQUIRE(valid && changes == 1 && calls == 1);
}
#endif

static void run() {
    std::ifstream file("parent.uib", std::ios::binary);
    REQUIRE(file);
    std::vector<uint8_t> bytes(std::istreambuf_iterator<char>(file), {});
    auto api = veyl::Api::discover();
    REQUIRE(api);
    auto app = veyl::App::create(api.value());
    REQUIRE(app);
    auto window = veyl::Window::create(app.value());
    auto bundle = veyl::Bundle::load(app.value(), bytes.data(), bytes.size());
    REQUIRE(window && bundle);
    auto mounted = demo::Parent::mount(window.value(), bundle.value());
    REQUIRE(mounted);
    auto& parent = mounted.value();
#ifdef TEST_DATA
    exercise(parent);
#else
    exercise(parent, app.value());
#endif
    REQUIRE(api.value().fw->unmount(parent.raw().handle()) == VEYL_OK);
}

int main() try {
    run();
    const void* raw = nullptr;
    REQUIRE(veyl_get_api(VEYL_API_DEBUG, 1, sizeof(VeylDebugApi), &raw) == VEYL_OK && raw);
    uint64_t live = 1;
    REQUIRE(static_cast<const VeylDebugApi*>(raw)->live_handle_count(&live) == VEYL_OK && live == 0);
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
