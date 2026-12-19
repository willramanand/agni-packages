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

static VeylValue integer(int64_t n) {
    VeylValue v{};
    v.type = VEYL_VALUE_I64;
    v.as.i = n;
    return v;
}

static VeylValue string_cell(std::string_view text_value) {
    VeylValue v{};
    v.type = VEYL_VALUE_STRING;
    v.as.s = text(text_value);
    return v;
}

static std::string_view as_text(const VeylValue& v) {
    REQUIRE(v.type == VEYL_VALUE_STRING);
    return {v.as.s.ptr, v.as.s.len};
}

// Keep the model populated during each patch. The large cases measure the
// store independently of node count. The visible case exercises mounted rows.
static void exercise_model(const veyl::Api& api, veyl::App& app, veyl::Instance& obj, veyl::Instance& other, uint64_t hash) {
    uint64_t revision = 1;
    for (size_t count : {100, 10000, 100000, 100}) {
        std::vector<VeylValue> cells;
        cells.reserve(2 * count);
        for (size_t i = 0; i < count; ++i) {
            cells.push_back(integer(7 * i + 5));
            cells.push_back(string_cell("Original"));
        }
        bool visible = count == 100 && revision > 1;
        VeylListDesc list{sizeof(VeylListDesc), 2, hash, count, cells.data(), text("id")};
        uint64_t rev = 0;
        REQUIRE(obj.set_list(0, list, &rev) && rev == ++revision);
        if (visible) { REQUIRE(obj.set_bool(1, true)); }
        REQUIRE(app.pump());
        VeylValue row[] = {cells[2 * (count - 1)], string_cell("Changed")};
        VeylValueDesc data{sizeof(VeylValueDesc), 2, hash, revision, row};
        VeylPatchDesc edit{sizeof(VeylPatchDesc), VEYL_PATCH_UPSERT, text("id"), data};
        REQUIRE(api.fw->batch_begin(app.handle()) == VEYL_OK);
        REQUIRE(obj.patch(0, edit, &rev) && rev == revision);
        REQUIRE(api.fw->batch_commit(app.handle()) == VEYL_OK);
        auto page = obj.read_cells(0, hash, 2, count - 2, 2, ++revision);
        REQUIRE(page && page.value().info.total_rows == count);
        REQUIRE(as_text(page.value().values[1]) == "Original");
        REQUIRE(as_text(page.value().values[3]) == "Changed");
        if (visible) { REQUIRE(obj.activate("Changed")); }
        std::cout << "model=" << count << " visible=" << visible << '\n';
    }
    // Failure in a later participant restores the displaced model row and
    // the earlier participant's mounted text before publishing revisions.
    VeylValue prior[] = {integer(11), string_cell("Before")};
    VeylListDesc list{sizeof(VeylListDesc), 2, hash, 1, prior, text("id")};
    uint64_t rev = 0;
    REQUIRE(obj.set_list(0, list, &rev));
    REQUIRE(obj.set_bool(1, true));
    prior[1] = string_cell("After");
    VeylValueDesc data{sizeof(VeylValueDesc), 2, hash, rev, prior};
    VeylPatchDesc edit{sizeof(VeylPatchDesc), VEYL_PATCH_UPSERT, text("id"), data};
    const std::string big((1024 * 1024) / 2 + 1, 'x');
    REQUIRE(api.fw->batch_begin(app.handle()) == VEYL_OK);
    REQUIRE(obj.patch(0, edit));
    REQUIRE(other.set_string(2, big));
    REQUIRE(api.fw->batch_commit(app.handle()) == VEYL_VM_FAILED);
    auto restored = obj.read_cells(0, hash, 2, 0, 1, rev);
    REQUIRE(restored && as_text(restored.value().values[1]) == "Before");
    REQUIRE(obj.activate("After").status() == VEYL_NOT_FOUND);
    REQUIRE(obj.activate("Before"));
    REQUIRE(api.fw->batch_begin(app.handle()) == VEYL_OK);
    REQUIRE(obj.patch(0, edit));
    REQUIRE(other.set_string(2, "short"));
    REQUIRE(api.fw->batch_commit(app.handle()) == VEYL_OK);
    auto changed = obj.read_cells(0, hash, 2, 0, 1, rev + 1);
    REQUIRE(changed && as_text(changed.value().values[1]) == "After");
    REQUIRE(api.fw->unmount(other.handle()) == VEYL_OK);
    REQUIRE(api.fw->unmount(obj.handle()) == VEYL_OK);
}

static void exercise_data(const veyl::Api& api, veyl::App& app, veyl::Instance& obj, uint64_t hash) {
    REQUIRE(obj.supports_data_1_1());
    const auto id = obj.handle();
    std::string label = "Display";
    VeylValue row[] = {integer(701), {}, integer(2), string_cell(label)};
    VeylValueDesc record{sizeof(VeylValueDesc), 4, hash, 1, row};
    uint64_t rev = 0;
    REQUIRE(obj.set_value(0, record, &rev) && rev == 2);
    REQUIRE(obj.set_value(0, record).status() == VEYL_MODEL_INCONSISTENT);
    record.expected_revision = 2;
    row[2] = integer(3);
    REQUIRE(obj.set_value(0, record).status() == VEYL_TYPE_MISMATCH);
    auto user = obj.read_cells(0, hash, 4, 0, 1, 2);
    REQUIRE(user && user.value().info.present && user.value().values.size() == 4);
    REQUIRE(user.value().values[1].type == VEYL_VALUE_NONE && user.value().values[2].as.i == 2);
    REQUIRE(as_text(user.value().values[3]) == "Display");
    row[2] = integer(2);
    auto missing = obj.read_cells(5, hash, 4, 0, 1, 1);
    REQUIRE(missing && !missing.value().info.present && missing.value().values.empty());
    VeylValueDesc maybe{sizeof(VeylValueDesc), 4, hash, 1, row};
    REQUIRE(obj.set_value(5, maybe, &rev) && rev == 2);
    maybe.expected_revision = 2;
    maybe.values = nullptr;
    REQUIRE(obj.set_value(5, maybe, &rev) && rev == 3);
    auto cleared = obj.read_cells(5, hash, 4, 0, 1, rev);
    REQUIRE(cleared && !cleared.value().info.present && cleared.value().info.total_rows == 0);
    VeylListDesc history{sizeof(VeylListDesc), 4, hash, 1, row, {}};
    REQUIRE(obj.set_list(6, history, &rev) && rev == 2);
    auto history_row = obj.read_cells(6, hash, 4, 0, 1, rev);
    REQUIRE(history_row && history_row.value().values[0].as.i == 701);
    auto absent = obj.read_cells(1, hash, 1, 0, 1, 1);
    REQUIRE(absent && !absent.value().info.present && absent.value().values[0].type == VEYL_VALUE_NONE);
    VeylValue email = string_cell("contact@example.org");
    VeylValueDesc scalar{sizeof(VeylValueDesc), 1, hash, 1, &email};
    REQUIRE(obj.set_value(1, scalar, &rev) && rev == 2);
    auto present = obj.read_cells(1, hash, 1, 0, 1, 2);
    REQUIRE(present && present.value().info.present);
    email = {};
    scalar.expected_revision = 2;
    REQUIRE(obj.set_value(1, scalar, &rev) && rev == 3);
    REQUIRE(as_text(present.value().values[0]) == "contact@example.org");
    REQUIRE(!obj.read_cells(1, hash, 1, 0, 1, 3).value().info.present);

    record.expected_revision = 1;
    VeylPatchDesc edit{sizeof(VeylPatchDesc), VEYL_PATCH_UPSERT, text("id"), record};
    REQUIRE(obj.patch(2, edit, &rev) && rev == 2);
    REQUIRE(obj.patch(2, edit).status() == VEYL_MODEL_INCONSISTENT);
    edit.data.expected_revision = 2;
    REQUIRE(obj.patch(2, edit, &rev) && rev == 2);
    label[0] = 'X';
    row[0] = integer(42);
    row[1] = string_cell("x@example.org");
    row[2] = integer(20);
    row[3] = string_cell("Other");
    REQUIRE(obj.patch(2, edit, &rev) && rev == 3);
    edit.data.expected_revision = 3;
    row[2] = integer(21);
    REQUIRE(obj.patch(2, edit).status() == VEYL_TYPE_MISMATCH);
    row[2] = integer(-7);
    edit.key = text("label");
    REQUIRE(obj.patch(2, edit).status() == VEYL_SCHEMA_MISMATCH);
    edit.key = text("id");
    REQUIRE(obj.read_cells(2, hash ^ 1, 4, 0, 1).status() == VEYL_SCHEMA_MISMATCH);
    REQUIRE(obj.read_cells(2, hash, 3, 0, 1).status() == VEYL_SCHEMA_MISMATCH);
    REQUIRE(obj.read_cells(2, hash, 4, SIZE_MAX, 1).status() == VEYL_INVALID_ARGUMENT);
    auto page = obj.read_cells(2, hash, 4, 1, SIZE_MAX, 3);
    REQUIRE(page && page.value().info.total_rows == 2 && page.value().info.rows == 1);
    REQUIRE(page.value().values[0].as.i == 42 && page.value().values[2].as.i == 20);
    REQUIRE(as_text(page.value().values[1]) == "x@example.org");
    REQUIRE(as_text(page.value().values[3]) == "Other");
    VeylValue untouched = integer(555);
    char buf[] = "a";
    VeylRangeDesc short_read{sizeof(VeylRangeDesc), 4, hash, 3, 0, 1, &untouched, 1, buf, 1};
    VeylRangeInfo sizing{};
    sizing.struct_size = sizeof(sizing);
    REQUIRE(obj.read_range(2, short_read, &sizing).status() == VEYL_BUFFER_TOO_SMALL);
    REQUIRE(sizing.byte_count == 7 && sizing.value_count == 4 && sizing.revision == 3);
    REQUIRE(untouched.as.i == 555 && buf[0] == 'a');
    REQUIRE(obj.patch(2, edit, &rev) && rev == 4);
    REQUIRE(obj.read_cells(2, hash, 4, 1, 1, 4).value().values[2].as.i == -7);
    REQUIRE(page.value().values[2].as.i == 20);
    REQUIRE(obj.activate("Display") && app.pump());
    REQUIRE(obj.read_cells(3, hash, 1, 0, 1, 2).value().values[0].as.i == 1);
    REQUIRE(obj.read_cells(4, hash, 1, 0, 1, 2).value().values[0].as.i == 2);
    REQUIRE(obj.set_i64(3, 3));
    REQUIRE(obj.read_cells(4, hash, 1, 0, 1, 3).value().values[0].as.i == 6);

    edit.operation = VEYL_PATCH_REMOVE;
    edit.data.field_count = 1;
    edit.data.expected_revision = 4;
    REQUIRE(api.fw->batch_begin(app.handle()) == VEYL_OK);
    REQUIRE(obj.set_i64(3, 8));
    REQUIRE(obj.patch(2, edit, &rev) && rev == 4);
    edit.data.expected_revision = 3;
    REQUIRE(obj.patch(2, edit).status() == VEYL_MODEL_INCONSISTENT);
    REQUIRE(api.fw->batch_commit(app.handle()) == VEYL_MODEL_INCONSISTENT);
    edit.data.expected_revision = 4;
    REQUIRE(obj.get_i64(3).value() == 3);
    REQUIRE(obj.read_cells(2, hash, 4, 0, 0, 4).value().info.total_rows == 2);

    // Removing and recreating the final row at the same position is a no-op.
    auto upsert = edit;
    upsert.operation = VEYL_PATCH_UPSERT;
    upsert.data.field_count = 4;
    REQUIRE(api.fw->batch_begin(app.handle()) == VEYL_OK);
    REQUIRE(obj.patch(2, edit));
    REQUIRE(obj.patch(2, upsert));
    REQUIRE(api.fw->batch_commit(app.handle()) == VEYL_OK);
    REQUIRE(obj.read_cells(2, hash, 4, 1, 1, 4).value().values[0].as.i == 42);
    REQUIRE(api.fw->batch_begin(app.handle()) == VEYL_OK);
    REQUIRE(obj.patch(2, edit));
    REQUIRE(api.fw->batch_abort(app.handle()) == VEYL_OK);
    REQUIRE(obj.read_cells(2, hash, 4, 0, 0, 4).value().info.total_rows == 2);

    // A full replacement supersedes earlier edits only. Reads return the
    // committed revision until publication and borrowed inputs are copied.
    VeylListDesc one{sizeof(VeylListDesc), 4, hash, 1, row, text("id")};
    REQUIRE(api.fw->batch_begin(app.handle()) == VEYL_OK);
    REQUIRE(obj.patch(2, edit));
    REQUIRE(obj.set_list(2, one));
    row[0] = integer(701);
    REQUIRE(obj.patch(2, upsert));
    row[0] = integer(42);
    REQUIRE(obj.patch(2, edit));
    REQUIRE(obj.read_cells(2, hash, 4, 0, 0, 4).value().info.total_rows == 2);
    REQUIRE(api.fw->batch_commit(app.handle()) == VEYL_OK);
    auto committed = obj.read_cells(2, hash, 4, 0, 1, 5);
    REQUIRE(committed && committed.value().info.total_rows == 1);
    REQUIRE(committed.value().values[0].as.i == 701);
    REQUIRE(as_text(committed.value().values[3]) == "Other");
    edit.data.expected_revision = 5;
    REQUIRE(obj.patch(2, edit, &rev) && rev == 5);
    REQUIRE(obj.read_cells(2, hash, 4, 0, 0).value().info.total_rows == 1);
    REQUIRE(api.fw->batch_begin(app.handle()) == VEYL_OK);
    REQUIRE(obj.set_i64(3, 10));
    record.expected_revision = 2;
    REQUIRE(obj.set_value(0, record));
    REQUIRE(api.fw->batch_commit(app.handle()) == VEYL_OK);
    REQUIRE(obj.read_cells(4, hash, 1, 0, 1, 4).value().values[0].as.i == 20);
    REQUIRE(obj.read_cells(0, hash, 4, 0, 1, 3).value().values[0].as.i == 42);
    // Deferred callback writes retain committed reads. One invalid edit
    // poisons all earlier writes, and a valid retry publishes exactly once.
    REQUIRE(app.pump());
    int attempts = 0, notifications = 0;
    upsert.data.expected_revision = 5;
    auto rows_sub = obj.on_change(2, [&](const VeylEvent& e) {
        REQUIRE(e.revision == 6);
        ++notifications;
    });
    auto writer = obj.on_change(3, [&](const VeylEvent&) {
        REQUIRE(obj.patch(2, upsert));
        row[3] = string_cell("Edited");
        REQUIRE(obj.patch(2, upsert));
        REQUIRE(obj.read_cells(2, hash, 4, 0, 0, 5).value().info.total_rows == 1);
        if (++attempts == 1) {
            row[2] = integer(3);
            REQUIRE(obj.patch(2, upsert).status() == VEYL_TYPE_MISMATCH);
            row[2] = integer(-7);
        }
    });
    REQUIRE(rows_sub && writer);
    REQUIRE(obj.set_i64(3, 12) && app.pump());
    REQUIRE(attempts == 1 && notifications == 0);
    REQUIRE(obj.read_cells(2, hash, 4, 0, 0, 5).value().info.total_rows == 1);
    REQUIRE(obj.set_i64(3, 13) && app.pump() && app.pump());
    REQUIRE(attempts == 2 && notifications == 1);
    REQUIRE(as_text(obj.read_cells(2, hash, 4, 1, 1, 6).value().values[3]) == "Edited");
    writer.value().reset();
    rows_sub.value().reset();
    REQUIRE(api.fw->unmount(id) == VEYL_OK);
    REQUIRE(obj.patch(2, edit).status() == VEYL_STALE_HANDLE);
    REQUIRE(obj.read_cells(2, hash, 4, 0, 1).status() == VEYL_STALE_HANDLE);
    REQUIRE(as_text(user.value().values[3]) == "Display");
    std::cout << "data=1.1 records=ok patch=ok ranges=ok\n";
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
    if (fixture == "model") {
        auto other = veyl::Instance::mount(window.value(), component.value());
        REQUIRE(other);
        exercise_model(api, app, parent, other.value(), hash);
        return;
    }
    if (fixture == "data") { exercise_data(api, app, parent, hash); return; }
    const bool keyed = fixture == "keyed";
    const bool roles = fixture == "roles";
    const char* label = roles ? "Editor" : "Display";
    const int64_t expected = roles ? 2 : (keyed ? 701 : 42);
    if (keyed) {
        REQUIRE(debug.activate(instance, text("Display")) == VEYL_NOT_FOUND);
        populate(data, parent, hash);
        // Update the forwarded child twice after reorder, preserving its identity.
        VeylValue fields[] = {integer(701), string_cell("Changed")};
        VeylValueDesc value{sizeof(VeylValueDesc), 2, hash, 3, fields};
        VeylPatchDesc edit{sizeof(VeylPatchDesc), VEYL_PATCH_UPSERT, text("id"), value};
        uint64_t rev = 0;
        REQUIRE(parent.patch(1, edit, &rev) && rev == 4);
        REQUIRE(debug.activate(instance, text("Display")) == VEYL_NOT_FOUND);
        fields[1] = string_cell("Display");
        edit.data.expected_revision = 4;
        REQUIRE(parent.patch(1, edit, &rev) && rev == 5);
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
    // Check before closing the app, which otherwise clears the handle
    // table even when unmount leaked an original or cloned subscription.
    struct Flight {
        const VeylFrameworkApi* fw;
        VeylInstance instance;
        int calls;
        int drops;
        VeylStatus status;
    };
    Flight flight{api.fw, instance, 0, 0, VEYL_OK};
    VeylCallback cb{sizeof(VeylCallback), 0, [](void* ud, void*, const void*) noexcept -> VeylStatus {
        auto& f = *static_cast<Flight*>(ud);
        ++f.calls;
        f.status = f.fw->unmount(f.instance);
        return VEYL_OK;
    }, &flight, nullptr, [](void* ud, void*) noexcept { ++static_cast<Flight*>(ud)->drops; }};
    uint64_t before = 0, after = 0;
    REQUIRE(debug.live_handle_count(&before) == VEYL_OK);
    VeylSub outstanding = 0;
    VeylHandle clone = 0, stale = 0;
    REQUIRE(api.fw->on_change(instance, 0, &cb, &outstanding) == VEYL_OK);
    REQUIRE(api.eng->handle_clone(outstanding, &clone) == VEYL_OK);
    if (fixture == "modern") {
        REQUIRE(parent.set_i64(0, first) && app.pump());
        REQUIRE(flight.calls == 1 && flight.status == VEYL_QUEUED);
    } else {
        REQUIRE(api.fw->unmount(instance) == VEYL_OK && flight.calls == 0);
    }
    REQUIRE(flight.drops == 1);
    REQUIRE(api.fw->off(outstanding) == VEYL_STALE_HANDLE);
    REQUIRE(api.eng->handle_release(clone) == VEYL_STALE_HANDLE);
    REQUIRE(debug.live_handle_count(&after) == VEYL_OK && after == before);
    REQUIRE(api.eng->handle_clone(outstanding, &stale) == VEYL_STALE_HANDLE);
    REQUIRE(flight.drops == 1);
    REQUIRE(debug.activate(instance, text(label)) == VEYL_STALE_HANDLE);
    uint64_t stale_rev = 123456;
    REQUIRE(parent.get_i64(0, &stale_rev).status() == VEYL_STALE_HANDLE);
    REQUIRE(api.fw->get_bool(instance, 0, nullptr, &stale_rev) == VEYL_STALE_HANDLE);
    REQUIRE(api.fw->get_f64(instance, 0, nullptr, &stale_rev) == VEYL_STALE_HANDLE);
    REQUIRE(api.fw->get_string(instance, 0, nullptr, 0, nullptr, &stale_rev) == VEYL_STALE_HANDLE);
    REQUIRE(api.fw->set_theme(instance, 0, 0) == VEYL_STALE_HANDLE);
    REQUIRE(parent.on(0, [](const VeylEvent&) {}).status() == VEYL_STALE_HANDLE);
    REQUIRE(parent.on_change(0, [](const VeylEvent&) {}).status() == VEYL_STALE_HANDLE);
    REQUIRE(stale_rev == 123456);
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
    REQUIRE(veyl_get_api(VEYL_API_DATA, 1, 32, &raw) == VEYL_OK && raw);
    const auto* prefix = static_cast<const VeylDataApi*>(raw);
    REQUIRE(prefix->set_list && prefix->header.minor >= 1);
    REQUIRE(veyl_get_api(VEYL_API_DATA, 1, sizeof(VeylDataApi) + 1, &raw) == VEYL_VERSION_UNSUPPORTED && !raw);
    REQUIRE(veyl_get_api(VEYL_API_DATA, 1, sizeof(VeylDataApi), &raw) == VEYL_OK && raw);
    const auto& data = *static_cast<const VeylDataApi*>(raw);
    REQUIRE(data.header.struct_size >= sizeof(VeylDataApi) && data.header.major == 1);
    std::ifstream file(argv[1], std::ios::binary);
    REQUIRE(file);
    std::vector<uint8_t> uib(std::istreambuf_iterator<char>(file), {});
    REQUIRE(!uib.empty());
    const auto hash = std::stoull(argv[2], nullptr, 16);
    const std::string_view fixture = argv[3];
    REQUIRE(fixture == "keyed" || fixture == "fixed" || fixture == "modern" || fixture == "roles" || fixture == "data" || fixture == "model");
    exercise(debug, data, uib, hash, fixture);
    uint64_t live = 1;
    REQUIRE(debug.live_handle_count(&live) == VEYL_OK && live == 0);
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
