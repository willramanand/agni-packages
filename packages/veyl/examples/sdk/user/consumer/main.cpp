#include "UserCard.hpp"

#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>

using app::types::User;
using app::types::UserRole;
static_assert(int(UserRole::viewer) == 0 && int(UserRole::editor) == 1 &&
              int(UserRole::administrator) == 2);

static void require(bool ok, const char* operation) {
    if (!ok) throw std::runtime_error(operation);
}

static void run() {
    std::ifstream file("users.uib", std::ios::binary);
    std::vector<uint8_t> bytes(std::istreambuf_iterator<char>(file), {});
    require(!file.bad() && !bytes.empty(), "Read UI bundle");
    auto api = veyl::Api::discover();
    require(api.is_ok(), "Discover SDK");
    auto engine = veyl::App::create(api.value());
    require(engine.is_ok(), "Create app");
    auto win = veyl::Window::create(engine.value());
    auto bundle = veyl::Bundle::load(engine.value(), bytes.data(), bytes.size());
    require(win && bundle, "Load bundle and create window");
    auto mounted = app::UserCard::mount(win.value(), bundle.value());
    require(mounted.is_ok(), "Find and mount app.UserCard");
    auto& card = mounted.value();
    User row{701, "Taylor", std::nullopt, UserRole::viewer};
    uint64_t revision = 0;
    require(card.set_users({row}, &revision).is_ok(), "Initialize user");
    int calls = 0;
    bool same = false;
    auto sub = card.on_picked_typed([&](auto event) noexcept {
        ++calls;
        same = event && event.value().role == row.role &&
               event.value().id == row.id && event.value().email == row.email;
    });
    require(sub.is_ok(), "Subscribe to picked");
    for (int i = 0; i < 3; ++i) {
        if (i > 0) {
            row.role = i == 1 ? UserRole::editor : UserRole::administrator;
            row.email = i == 1 ? "taylor@example.org" : "";
            require(card.upsert_users(row, revision, &revision).is_ok(), "Edit user");
        }
        auto page = card.read_users(0, 1, nullptr, nullptr, revision);
        require(page && page.value().size() == 1, "Read edited row");
        const auto& got = page.value().front();
        require(got.id == row.id && got.name == row.name && got.role == row.role &&
                got.email == row.email, "Round-trip optional email and role");
        require(card.raw().activate(row.name).is_ok(), "Click user");
        auto id = card.get_selected();
        require(id && id.value() == row.id && calls == i, "Commit before dispatch");
        require(engine.value().pump() && calls == i + 1 && same, "Receive typed event");
    }
    sub.value().reset();
    require(card.raw().activate(row.name) && engine.value().pump() && calls == 3, "Unsubscribe");
    require(card.remove_users(row.id, revision).is_ok(), "Remove user");
}

int main() {
    try {
        run(); // All generated and SDK handles have left scope.
        const void* raw = nullptr;
        require(veyl_get_api(VEYL_API_DEBUG, 1, sizeof(VeylDebugApi), &raw) == VEYL_OK && raw,
                "Get debug counters");
        uint64_t live = 1;
        require(static_cast<const VeylDebugApi*>(raw)->live_handle_count(&live) == VEYL_OK && !live,
                "Release all handles");
        std::cout << "C++ app.UserCard passed 3 typed events, 3 roles, null/value/empty email, zero live handles\n";
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
