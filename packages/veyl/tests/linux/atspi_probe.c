#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct { uint64_t w[8]; } DBusErrorBuf;
typedef struct { uint64_t w[16]; } DBusIterBuf;

static void* load_sym(void* lib, const char* name) {
    void* p = dlsym(lib, name);
    if (!p) {
        fprintf(stderr, "FAIL: dlsym(%s) failed: %s\n", name, dlerror());
        exit(2);
    }
    return p;
}

typedef void (*fn_error_init_t)(DBusErrorBuf*);
typedef void (*fn_error_free_t)(DBusErrorBuf*);
typedef void* (*fn_bus_get_t)(int, DBusErrorBuf*);
typedef void (*fn_conn_unref_t)(void*);
typedef void* (*fn_msg_new_call_t)(const char*, const char*, const char*, const char*);
typedef void* (*fn_send_block_t)(void*, void*, int, DBusErrorBuf*);
typedef void (*fn_msg_unref_t)(void*);
typedef int (*fn_iter_init_t)(void*, DBusIterBuf*);
typedef void (*fn_iter_append_init_t)(void*, DBusIterBuf*);
typedef int (*fn_iter_get_type_t)(DBusIterBuf*);
typedef void (*fn_iter_get_basic_t)(DBusIterBuf*, void*);
typedef int (*fn_iter_append_basic_t)(DBusIterBuf*, int, const void*);

static fn_error_init_t p_err_init;
static fn_error_free_t p_err_free;
static fn_bus_get_t p_bus_get;
static fn_conn_unref_t p_conn_unref;
static fn_msg_new_call_t p_new_call;
static fn_send_block_t p_send_block;
static fn_msg_unref_t p_msg_unref;
static fn_iter_init_t p_iter_init;
static fn_iter_append_init_t p_iter_app_init;
static fn_iter_get_type_t p_iter_type;
static fn_iter_get_basic_t p_iter_get;
static fn_iter_append_basic_t p_iter_put;

static const char* TARGET_BUS = "org.veyl.a11y.LumenProbe";

static void* call_method_i32(void* conn, const char* path, const char* iface, const char* method, int has_arg, int arg_i32) {
    void* m = p_new_call(TARGET_BUS, path, iface, method);
    if (!m) return NULL;
    if (has_arg) {
        DBusIterBuf it = {0};
        p_iter_app_init(m, &it);
        p_iter_put(&it, 'i', &arg_i32);
    }
    DBusErrorBuf err = {0};
    p_err_init(&err);
    void* rep = p_send_block(conn, m, 3000, &err);
    p_err_free(&err);
    p_msg_unref(m);
    return rep;
}

static void* call_method_str(void* conn, const char* path, const char* iface, const char* method, const char* arg) {
    void* m = p_new_call(TARGET_BUS, path, iface, method);
    if (!m) return NULL;
    DBusIterBuf it = {0};
    p_iter_app_init(m, &it);
    p_iter_put(&it, 's', &arg);
    DBusErrorBuf err = {0};
    p_err_init(&err);
    void* rep = p_send_block(conn, m, 3000, &err);
    p_err_free(&err);
    p_msg_unref(m);
    return rep;
}

static char* reply_str(void* rep) {
    if (!rep) return NULL;
    DBusIterBuf it = {0};
    if (!p_iter_init(rep, &it) || p_iter_type(&it) != 's') return NULL;
    const char* s = NULL;
    p_iter_get(&it, &s);
    const char* src = s ? s : "";
    size_t len = strlen(src);
    char* copy = (char*)malloc(len + 1);
    if (copy) memcpy(copy, src, len + 1);
    return copy;
}

static int reply_i32(void* rep, int* out) {
    if (!rep) return 0;
    DBusIterBuf it = {0};
    if (!p_iter_init(rep, &it)) return 0;
    int t = p_iter_type(&it);
    if (t == 'i' || t == 'u' || t == 'b') {
        p_iter_get(&it, out);
        return 1;
    }
    return 0;
}

int main(void) {
    void* lib = dlopen("libdbus-1.so.3", RTLD_NOW);
    if (!lib) lib = dlopen("libdbus-1.so", RTLD_NOW);
    if (!lib) {
        fprintf(stderr, "FAIL: dlopen(libdbus-1.so.3) failed\n");
        return 2;
    }

    p_err_init = (fn_error_init_t)load_sym(lib, "dbus_error_init");
    p_err_free = (fn_error_free_t)load_sym(lib, "dbus_error_free");
    p_bus_get = (fn_bus_get_t)load_sym(lib, "dbus_bus_get");
    p_conn_unref = (fn_conn_unref_t)load_sym(lib, "dbus_connection_unref");
    p_new_call = (fn_msg_new_call_t)load_sym(lib, "dbus_message_new_method_call");
    p_send_block = (fn_send_block_t)load_sym(lib, "dbus_connection_send_with_reply_and_block");
    p_msg_unref = (fn_msg_unref_t)load_sym(lib, "dbus_message_unref");
    p_iter_init = (fn_iter_init_t)load_sym(lib, "dbus_message_iter_init");
    p_iter_app_init = (fn_iter_append_init_t)load_sym(lib, "dbus_message_iter_init_append");
    p_iter_type = (fn_iter_get_type_t)load_sym(lib, "dbus_message_iter_get_arg_type");
    p_iter_get = (fn_iter_get_basic_t)load_sym(lib, "dbus_message_iter_get_basic");
    p_iter_put = (fn_iter_append_basic_t)load_sym(lib, "dbus_message_iter_append_basic");

    DBusErrorBuf err = {0};
    p_err_init(&err);
    void* conn = p_bus_get(0, &err);
    p_err_free(&err);
    if (!conn) {
        fprintf(stderr, "FAIL: dbus_bus_get failed\n");
        return 2;
    }

    const char* root = "/org/a11y/atspi/accessible/root";
    int role = 0, child_cnt = 0;
    void* r_role = call_method_i32(conn, root, "org.a11y.atspi.Accessible", "GetRole", 0, 0);
    if (!reply_i32(r_role, &role) || role != 23) {
        fprintf(stderr, "FAIL: expected Frame role=23 got %d\n", role);
        return 1;
    }
    p_msg_unref(r_role);

    void* r_cnt = call_method_i32(conn, root, "org.a11y.atspi.Accessible", "GetChildCount", 0, 0);
    if (!reply_i32(r_cnt, &child_cnt) || child_cnt < 5) {
        fprintf(stderr, "FAIL: expected >= 5 children on Lumen root, got %d\n", child_cnt);
        return 1;
    }
    p_msg_unref(r_cnt);

    char btn_path[128] = {0};
    char inp_path[128] = {0};
    for (int i = 0; i < child_cnt; i++) {
        void* r_ch = call_method_i32(conn, root, "org.a11y.atspi.Accessible", "GetChildAtIndex", 1, i);
        char* cpath = reply_str(r_ch);
        if (r_ch) p_msg_unref(r_ch);
        if (!cpath || !cpath[0]) { free(cpath); continue; }

        int cr = 0;
        void* r_cr = call_method_i32(conn, cpath, "org.a11y.atspi.Accessible", "GetRole", 0, 0);
        reply_i32(r_cr, &cr);
        if (r_cr) p_msg_unref(r_cr);
        if (cr == 43 && !btn_path[0]) snprintf(btn_path, sizeof(btn_path), "%s", cpath);
        if (cr == 61 && !inp_path[0]) snprintf(inp_path, sizeof(inp_path), "%s", cpath);
        free(cpath);
    }

    if (!btn_path[0] || !inp_path[0]) {
        fprintf(stderr, "FAIL: missing btn(%s) or inp(%s)\n", btn_path, inp_path);
        return 1;
    }

    int act_ok = 0;
    void* r_act = call_method_i32(conn, btn_path, "org.a11y.atspi.Action", "DoAction", 1, 0);
    if (!reply_i32(r_act, &act_ok) || !act_ok) {
        fprintf(stderr, "FAIL: DoAction(0) returned %d\n", act_ok);
        return 1;
    }
    p_msg_unref(r_act);

    int set_ok = 0;
    void* r_set = call_method_str(conn, inp_path, "org.a11y.atspi.EditableText", "SetTextContents", "terminal");
    if (!reply_i32(r_set, &set_ok) || !set_ok) {
        fprintf(stderr, "FAIL: SetTextContents returned %d\n", set_ok);
        return 1;
    }
    p_msg_unref(r_set);

    void* r_txt = call_method_i32(conn, inp_path, "org.a11y.atspi.Text", "GetText", 0, 0);
    char* cur_txt = reply_str(r_txt);
    if (r_txt) p_msg_unref(r_txt);
    if (!cur_txt || strcmp(cur_txt, "terminal") != 0) {
        fprintf(stderr, "FAIL: GetText returned '%s' expected 'terminal'\n", cur_txt ? cur_txt : "(null)");
        free(cur_txt);
        return 1;
    }
    free(cur_txt);

    void* r_sd = call_method_i32(conn, root, "org.veyl.Probe", "Shutdown", 0, 0);
    if (r_sd) p_msg_unref(r_sd);

    p_conn_unref(conn);
    dlclose(lib);
    printf("ATSPI_PROBE_OK root_role=%d children=%d\n", role, child_cnt);
    return 0;
}
