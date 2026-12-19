/* Independent C11 consumer of the public Data tables and actual UIX bundles. */
#include "veyl/veyl_framework.h"

#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CHECK(expr) do { if (!(expr)) { \
    fprintf(stderr, "line %d: %s\n", __LINE__, #expr); exit(1); \
} } while (0)
#define STATUS(expr, want) do { VeylStatus status_ = (expr); if (status_ != (want)) { \
    fprintf(stderr, "line %d: %s returned %d, expected %s\n", __LINE__, #expr, (int)status_, #want); \
    exit(1); \
} } while (0)
#define OK(expr) STATUS(expr, VEYL_OK)

/* A 1.0 caller knows exactly one entry and requests only that prefix. */
typedef struct Data10 {
    VeylApiHeader header;
    VeylStatus (*set_list)(VeylInstance, uint32_t, const VeylListDesc*, uint64_t*);
} Data10;
_Static_assert(sizeof(Data10) == offsetof(VeylDataApi, set_value), "Data 1.0 prefix changed");

static const VeylEngineApi *engine;
static const VeylFrameworkApi *fw;
static const VeylDebugApi *debug;
static const VeylDataApi *data;
static VeylApp app;
static VeylInstance inst;
static uint64_t hash;

static const void *query(uint32_t api, uint32_t major, uint32_t size) {
    const void *out = NULL;
    OK(veyl_get_api(api, major, size, &out));
    CHECK(out);
    return out;
}

static VeylStr text(const char *s) { return (VeylStr){s, strlen(s)}; }
static VeylValue integer(int64_t i) { return (VeylValue){.type = VEYL_VALUE_I64, .as.i = i}; }
static VeylValue string(const char *s) { return (VeylValue){.type = VEYL_VALUE_STRING, .as.s = text(s)}; }

static void check_text(VeylValue v, const char *s) {
    CHECK(v.type == VEYL_VALUE_STRING && v.as.s.len == strlen(s));
    CHECK(v.as.s.ptr && memcmp(v.as.s.ptr, s, v.as.s.len) == 0);
}

static void check_int(uint32_t slot, int64_t expected, uint64_t revision) {
    int64_t n;
    uint64_t rev;
    OK(fw->get_i64(inst, slot, &n, &rev));
    CHECK(n == expected && rev == revision);
}

enum { USER = 0, USERS = 2, COUNT = 3, DOUBLED = 4, MAYBE = 5, HISTORY = 6 };
enum { ID, EMAIL, ROLE, LABEL, WIDTH };

static void records(void) {
    uint64_t rev;
    char name[] = "Zo\xc3\xab";
    VeylValue row[] = {integer(701), {0}, integer(-7), string(name)};
    VeylValueDesc value = {sizeof value, WIDTH, hash, 1, row};
    OK(data->set_value(inst, USER, &value, &rev));
    CHECK(rev == 2);
    name[0] = 'X';
    STATUS(data->set_value(inst, USER, &value, NULL), VEYL_MODEL_INCONSISTENT);
    value.expected_revision = 2;
    value.interface_hash ^= 1;
    STATUS(data->set_value(inst, USER, &value, NULL), VEYL_SCHEMA_MISMATCH);
    value.interface_hash = hash;
    row[ROLE] = integer(3);
    STATUS(data->set_value(inst, USER, &value, NULL), VEYL_TYPE_MISMATCH);

    VeylValue cells[WIDTH];
    char bytes[sizeof name - 1];
    VeylRangeDesc req = {sizeof req, WIDTH, hash, 2, 0, 1, cells, WIDTH, bytes, sizeof bytes};
    VeylRangeInfo info = {.struct_size = sizeof info};
    OK(data->read_range(inst, USER, &req, &info));
    CHECK(info.present && info.revision == 2 && info.rows == 1 && info.byte_count == sizeof bytes);
    CHECK(cells[ID].type == VEYL_VALUE_I64 && cells[ID].as.i == 701);
    CHECK(cells[EMAIL].type == VEYL_VALUE_NONE);
    CHECK(cells[ROLE].type == VEYL_VALUE_I64 && cells[ROLE].as.i == -7);
    CHECK(cells[LABEL].as.s.ptr == bytes);
    check_text(cells[LABEL], "Zo\xc3\xab");

    row[ROLE] = integer(20);
    value.expected_revision = 1;
    OK(data->set_value(inst, MAYBE, &value, &rev));
    CHECK(rev == 2);
    OK(data->read_range(inst, MAYBE, &req, &info));
    CHECK(info.present && info.rows == 1);
    value.expected_revision = rev;
    value.values = NULL;
    OK(data->set_value(inst, MAYBE, &value, &rev));
    CHECK(rev == 3);
    req.expected_revision = rev;
    OK(data->read_range(inst, MAYBE, &req, &info));
    CHECK(!info.present && info.total_rows == 0 && info.value_count == 0);
}

static void collections(void) {
    Data10 old;
    memcpy(&old, query(VEYL_API_DATA, 1, sizeof old), sizeof old);
    CHECK(old.header.major == 1 && old.header.struct_size >= sizeof old && old.set_list);
    VeylValue rows[] = {
        integer(17), {0}, integer(-7), string("First"),
        integer(42), string("old@example.org"), integer(20), string("Second")
    };
    VeylListDesc list = {sizeof list, WIDTH, hash, 2, rows, text("id")};
    uint64_t rev;
    OK(old.set_list(inst, USERS, &list, &rev));
    CHECK(rev == 2);
    rows[ID] = integer(42);
    STATUS(data->set_list(inst, USERS, &list, NULL), VEYL_DUPLICATE_KEY);
    rows[ID] = integer(17);
    rows[ROLE] = integer(0);
    STATUS(data->set_list(inst, USERS, &list, NULL), VEYL_TYPE_MISMATCH);
    rows[ROLE] = integer(-7);
    list.key = text("");
    OK(data->set_list(inst, HISTORY, &list, &rev));
    CHECK(rev == 2);

    VeylValue row[] = {integer(42), string("new@example.org"), integer(2), string("Edited")};
    VeylPatchDesc edit = {sizeof edit, VEYL_PATCH_UPSERT, text("id"), {sizeof edit.data, WIDTH, hash, 2, row}};
    OK(data->patch(inst, USERS, &edit, &rev));
    CHECK(rev == 3);
    STATUS(data->patch(inst, USERS, &edit, NULL), VEYL_MODEL_INCONSISTENT);
    edit.data.expected_revision = 3;
    OK(data->patch(inst, USERS, &edit, &rev));
    CHECK(rev == 3);
    row[ROLE] = integer(21);
    STATUS(data->patch(inst, USERS, &edit, NULL), VEYL_TYPE_MISMATCH);
    row[ROLE] = integer(2);
    edit.key = text("label");
    STATUS(data->patch(inst, USERS, &edit, NULL), VEYL_SCHEMA_MISMATCH);
    edit.key = text("id");

    /* Ask for the entire suffix. Only info changes when bytes fall short. */
    VeylValue cells[WIDTH] = {integer(555)};
    char bytes[sizeof "new@example.org" + sizeof "Edited" - 2] = {'!'};
    VeylRangeDesc req = {sizeof req, WIDTH, hash, 0, 1, SIZE_MAX, cells, WIDTH, bytes, sizeof bytes - 1};
    VeylRangeInfo info = {.struct_size = sizeof info};
    req.interface_hash ^= 1;
    STATUS(data->read_range(inst, USERS, &req, &info), VEYL_SCHEMA_MISMATCH);
    req.interface_hash = hash;
    STATUS(data->read_range(inst, USERS, &req, &info), VEYL_BUFFER_TOO_SMALL);
    CHECK(info.present && info.total_rows == 2 && info.rows == 1 && info.revision == 3);
    CHECK(info.value_count == WIDTH && info.byte_count == sizeof bytes);
    CHECK(cells[ID].as.i == 555 && bytes[0] == '!');
    req.expected_revision = info.revision;
    req.byte_capacity = info.byte_count;
    OK(data->read_range(inst, USERS, &req, &info));
    CHECK(cells[ID].type == VEYL_VALUE_I64 && cells[ID].as.i == 42);
    CHECK(cells[ROLE].type == VEYL_VALUE_I64 && cells[ROLE].as.i == 2);
    check_text(cells[EMAIL], "new@example.org");
    check_text(cells[LABEL], "Edited");

    uint32_t flags;
    OK(debug->activate(inst, text("Edited")));
    OK(engine->app_pump(app, 0, &flags));
    check_int(COUNT, 1, 2);
    check_int(DOUBLED, 2, 2);
    edit.operation = VEYL_PATCH_REMOVE;
    edit.data.field_count = 1;
    OK(fw->batch_begin(app));
    OK(fw->set_i64(inst, COUNT, 99, NULL));
    OK(data->patch(inst, USERS, &edit, &rev));
    CHECK(rev == 3);
    edit.data.expected_revision = 2;
    STATUS(data->patch(inst, USERS, &edit, NULL), VEYL_MODEL_INCONSISTENT);
    STATUS(fw->batch_commit(app), VEYL_MODEL_INCONSISTENT);
    check_int(COUNT, 1, 2);
    check_int(DOUBLED, 2, 2);
    OK(data->read_range(inst, USERS, &req, &info));
    CHECK(info.total_rows == 2 && cells[ID].as.i == 42);
    edit.data.expected_revision = 3;
    OK(fw->batch_begin(app));
    OK(data->patch(inst, USERS, &edit, &rev));
    CHECK(rev == 3);
    OK(fw->batch_commit(app));
    STATUS(data->read_range(inst, USERS, &req, &info), VEYL_MODEL_INCONSISTENT);
    check_text(cells[LABEL], "Edited");
    req.expected_revision = 4;
    req.first = 0;
    OK(data->read_range(inst, USERS, &req, &info));
    CHECK(info.total_rows == 1 && cells[ID].as.i == 17);
    check_text(cells[LABEL], "First");
    req.expected_revision = 2;
    req.row_count = 0;
    OK(data->read_range(inst, HISTORY, &req, &info));
    CHECK(info.total_rows == 2 && info.rows == 0);
    puts("Data 1.0 prefix, records, lists, model, revisions, ranges and keyed edits passed");
}

typedef struct Watch { unsigned calls, drops; } Watch;

static VeylStatus event(void *ctx, void *unused, const void *payload) {
    Watch *w = ctx;
    const VeylEvent *e = payload;
    CHECK(!unused && !w->drops && e && e->struct_size >= sizeof *e);
    CHECK(e->instance == inst && e->slot == UINT32_MAX && e->origin == VEYL_ORIGIN_USER);
    CHECK(e->event_id == 0 && e->revision == 2 && e->arg_count == 1 && e->args);
    CHECK(e->args[0].type == VEYL_VALUE_I64 && e->args[0].as.i == 2);
    ++w->calls;
    return VEYL_OK;
}

static void drop(void *ctx, void *unused) {
    Watch *w = ctx;
    CHECK(!unused && !w->drops);
    ++w->drops;
}

static void roles(void) {
    Watch w = {0};
    VeylCallback cb = {.struct_size = sizeof cb, .fn = event, .ud1 = &w, .drop = drop};
    VeylSub sub;
    OK(fw->on(inst, 0, &cb, &sub));
    VeylValue bad = integer(0);
    VeylValueDesc value = {sizeof value, 1, hash, 1, &bad};
    STATUS(data->set_value(inst, 0, &value, NULL), VEYL_TYPE_MISMATCH);
    check_int(0, -7, 1);
    uint32_t flags;
    OK(engine->app_pump(app, 0, &flags));
    CHECK(!w.calls && !w.drops);
    OK(debug->activate(inst, text("Editor")));
    check_int(0, 2, 2);
    CHECK(!w.calls);
    OK(engine->app_pump(app, 0, &flags));
    CHECK(w.calls == 1 && !w.drops);
    OK(fw->off(sub));
    CHECK(w.drops == 1);
    OK(debug->activate(inst, text("Editor")));
    OK(engine->app_pump(app, 0, &flags));
    CHECK(w.calls == 1 && w.drops == 1);
    puts("Enum rejection, typed navigation event and subscription disposal passed");
}

static VeylBundle load(const char *path) {
#ifdef _MSC_VER
    FILE *f;
    CHECK(fopen_s(&f, path, "rb") == 0);
#else
    FILE *f = fopen(path, "rb");
#endif
    CHECK(f && !fseek(f, 0, SEEK_END));
    long n = ftell(f);
    CHECK(n > 0);
    rewind(f);
    uint8_t *bytes = malloc((size_t)n);
    CHECK(bytes && fread(bytes, 1, (size_t)n, f) == (size_t)n);
    CHECK(!fclose(f));
    VeylBundle bundle;
    OK(fw->bundle_load(app, (VeylBytes){bytes, (size_t)n}, &bundle));
    free(bytes);
    return bundle;
}

int main(int argc, char **argv) {
    CHECK(argc == 4);
    char *end;
    hash = strtoull(argv[3], &end, 0);
    CHECK(hash && !*end);
    engine = query(VEYL_API_ENGINE, VEYL_ENGINE_ABI_MAJOR, sizeof *engine);
    fw = query(VEYL_API_FRAMEWORK, VEYL_FRAMEWORK_ABI_MAJOR, sizeof *fw);
    debug = query(VEYL_API_DEBUG, 1, sizeof *debug);
    data = query(VEYL_API_DATA, VEYL_DATA_ABI_MAJOR, sizeof *data);
    CHECK(data->header.major == 1 && data->header.minor >= 1 && data->header.struct_size >= sizeof *data);
    const void *reject = NULL;
    STATUS(veyl_get_api(VEYL_API_DATA, 2, sizeof *data, &reject), VEYL_VERSION_UNSUPPORTED);
    VeylWindow win;
    VeylComponent comp;
    OK(engine->app_create(NULL, &app));
    OK(engine->window_create(app, NULL, &win));
    VeylBundle bundle = load(argv[2]);
    STATUS(fw->component_find(bundle, text("demo.Parent"), hash ^ 1, &comp), VEYL_SCHEMA_MISMATCH);
    OK(fw->component_find(bundle, text("demo.Parent"), hash, &comp));
    OK(fw->mount(win, comp, NULL, &inst));
    if (strcmp(argv[1], "data") == 0) {
        records();
        collections();
    } else {
        CHECK(strcmp(argv[1], "roles") == 0);
        roles();
    }
    OK(fw->unmount(inst));
    VeylRangeDesc req = {.struct_size = sizeof req, .field_count = 1, .interface_hash = hash};
    VeylRangeInfo info = {.struct_size = sizeof info};
    STATUS(data->read_range(inst, 0, &req, &info), VEYL_STALE_HANDLE);
    OK(engine->handle_release(inst));
    OK(engine->handle_release(comp));
    OK(engine->handle_release(bundle));
    OK(engine->handle_release(win));
    OK(engine->handle_release(app));
    uint64_t live;
    OK(debug->live_handle_count(&live));
    CHECK(live == 0);
    puts("C11 Data 1.1 passed, zero live handles");
    return 0;
}
