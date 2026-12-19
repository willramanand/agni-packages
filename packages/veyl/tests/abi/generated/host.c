#include "parent.h"

#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define OK(call) assert((call) == VEYL_OK)

static const void* table(uint32_t kind, uint32_t size) {
    const void* raw = NULL;
    OK(veyl_get_api(kind, 1, size, &raw));
    assert(raw);
    return raw;
}

static VeylStr text(const char* str) { return (VeylStr){str, strlen(str)}; }

typedef struct Watch { int calls, drops; char label[16]; } Watch;

static VeylStatus event(void* ctx, void* unused, const void* payload) {
    Watch* watch = ctx;
    veyl_demo_parent_navigated_args args;
    OK(veyl_demo_parent_decode_event_navigated(payload, &args));
    assert(!unused && !watch->drops && args.id == 701 && args.role == veyl_demo_types_Role_editor);
    assert(args.label.len < sizeof watch->label);
    memcpy(watch->label, args.label.ptr, args.label.len);
    watch->label[args.label.len] = 0;
    ++watch->calls;
    return VEYL_OK;
}

static void drop(void* ctx, void* unused) {
    assert(!unused);
    ++((Watch*)ctx)->drops;
}

int main(void) {
    const VeylEngineApi* engine = table(VEYL_API_ENGINE, sizeof *engine);
    const VeylFrameworkApi* fw = table(VEYL_API_FRAMEWORK, sizeof *fw);
    const VeylDebugApi* debug = table(VEYL_API_DEBUG, sizeof *debug);
    const VeylDataApi* data = table(VEYL_API_DATA, sizeof *data);
#ifdef _WIN32
    FILE* file = NULL;
    assert(fopen_s(&file, "parent.uib", "rb") == 0);
#else
    FILE* file = fopen("parent.uib", "rb");
#endif
    assert(file && !fseek(file, 0, SEEK_END));
    long n = ftell(file);
    assert(n > 0);
    rewind(file);
    uint8_t* bytes = malloc((size_t)n);
    assert(bytes && fread(bytes, 1, (size_t)n, file) == (size_t)n);
    fclose(file);
    VeylApp app;
    VeylWindow win;
    VeylBundle bundle;
    VeylInstance inst;
    OK(engine->app_create(NULL, &app));
    OK(engine->window_create(app, NULL, &win));
    OK(fw->bundle_load(app, (VeylBytes){bytes, (size_t)n}, &bundle));
    free(bytes);
    OK(veyl_demo_parent_mount_from(engine, fw, win, bundle, NULL, &inst));

    veyl_demo_types_User row = {.id = 701, .role = veyl_demo_types_Role_guest, .label = text("First")};
    uint64_t rev = 0;
    OK(veyl_demo_parent_set_user(data, inst, &row, 1, &rev));
    assert(rev == 2);
    OK(veyl_demo_parent_clear_user(data, inst, rev, &rev));
    VeylRangeInfo info;
    VeylRangeDesc range = {.row_count = 1};
    OK(veyl_demo_parent_read_user(data, inst, range, &info));
    assert(!info.present && info.revision == 3);

    VeylValue cells[4];
    OK(veyl_demo_parent_set_users(data, inst, &row, 1, cells, 4, &rev));
    assert(rev == 2);
    row.has_email = 1;
    row.email = text("user@example.org");
    row.role = veyl_demo_types_Role_editor;
    row.label = text("Display");
    assert(veyl_demo_parent_upsert_users(data, inst, &row, 1, NULL) == VEYL_MODEL_INCONSISTENT);
    OK(veyl_demo_parent_upsert_users(data, inst, &row, 2, &rev));
    assert(rev == 3);
    assert(veyl_demo_parent_read_users(data, inst, range, &info) == VEYL_BUFFER_TOO_SMALL);
    assert(info.value_count == 4 && info.total_rows == 1 && info.revision == 3);
    char strings[128];
    range.expected_revision = info.revision;
    range.values = cells;
    range.value_capacity = 4;
    range.bytes = strings;
    range.byte_capacity = sizeof strings;
    OK(veyl_demo_parent_read_users(data, inst, range, &info));
    veyl_demo_types_User got;
    OK(veyl_demo_parent_decode_users(cells, info.value_count, &got));
    assert(got.id == 701 && got.has_email && got.email.len == row.email.len);
    assert(!memcmp(got.email.ptr, row.email.ptr, row.email.len) && got.role == row.role);

    Watch watch = {0};
    VeylCallback cb = {.struct_size = sizeof cb, .fn = event, .ud1 = &watch, .drop = drop};
    VeylSub sub;
    OK(fw->on(inst, VEYL_DEMO_PARENT_EVENT_NAVIGATED, &cb, &sub));
    OK(debug->activate(inst, text("Display")));
    int64_t selected = 0;
    OK(veyl_demo_parent_get_selected(fw, inst, &selected, NULL));
    assert(selected == 701 && watch.calls == 0);
    uint32_t flags;
    OK(engine->app_pump(app, 0, &flags));
    assert(watch.calls == 1 && !strcmp(watch.label, "Display"));
    OK(fw->off(sub));
    OK(debug->activate(inst, text("Display")));
    OK(engine->app_pump(app, 0, &flags));
    assert(watch.calls == 1 && watch.drops == 1);

    OK(veyl_demo_parent_remove_users(data, inst, 701, rev, &rev));
    assert(rev == 4 && debug->activate(inst, text("Display")) == VEYL_NOT_FOUND);
    OK(fw->unmount(inst));
    assert(veyl_demo_parent_read_users(data, inst, range, &info) == VEYL_STALE_HANDLE);
    assert(veyl_demo_parent_get_selected(fw, inst, &selected, NULL) == VEYL_STALE_HANDLE);
    OK(engine->handle_release(inst));
    OK(engine->handle_release(bundle));
    OK(engine->handle_release(win));
    OK(engine->handle_release(app));
    uint64_t live = 1;
    OK(debug->live_handle_count(&live));
    assert(!live);
    return 0;
}
