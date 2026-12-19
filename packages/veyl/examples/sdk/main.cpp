#include "Settings.hpp"

#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>

namespace {
void require(bool ok, const char* operation) {
    if (!ok) throw std::runtime_error(operation);
}

void run() {
    std::ifstream file("settings.uib", std::ios::binary);
    require(file.is_open(), "Open settings.uib in the application directory");
    std::vector<uint8_t> bytes(std::istreambuf_iterator<char>(file), {});
    require(!bytes.empty() && !file.bad(), "Read settings.uib");

    auto api = veyl::Api::discover();
    require(api.is_ok(), "Negotiate Veyl ABI");
    auto app = veyl::App::create(api.value());
    require(app.is_ok(), "Create application");
    auto window = veyl::Window::create(app.value());
    require(window.is_ok(), "Create window");
    auto bundle = veyl::Bundle::load(app.value(), bytes.data(), bytes.size());
    require(bundle.is_ok(), "Load UI bundle");
    auto mounted = sample::Settings::mount(window.value(), bundle.value());
    require(mounted.is_ok(), "Match the generated interface and mount Settings");
    auto& settings = mounted.value();

    uint64_t revision = 0;
    require(settings.set_tabs({{11, "General"}, {701, "Screen"}}, &revision).is_ok(),
            "Set initial tabs");
    require(settings.upsert_tabs({701, "Display"}, revision, &revision).is_ok(),
            "Edit one tab by key");
    int calls = 0;
    bool correct = false;
    auto subscription = settings.on_navigated_typed([&](auto event) noexcept {
        ++calls;
        correct = event.is_ok() && event.value().id == 701 && event.value().label == "Display";
    });
    require(subscription.is_ok(), "Subscribe to navigated");
    require(settings.raw().activate("Display").is_ok(), "Activate the edited tab");
    auto selected = settings.get_selected();
    require(selected.is_ok() && selected.value() == 701 && calls == 0, "Commit before callback");
    require(app.value().pump().is_ok() && calls == 1 && correct, "Deliver the typed event");
    subscription.value().reset();
    require(settings.raw().activate("General").is_ok() && app.value().pump().is_ok() && calls == 1,
            "Cancel the subscription");
    std::cout << "Selected " << selected.value() << " (Display), received " << calls << " event\n";
}
}

int main() {
    try {
        run();
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
