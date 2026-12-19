#ifndef VEYL_FRAMEWORK_H
#define VEYL_FRAMEWORK_H

#include "veyl.h"

#ifdef __cplusplus
extern "C" {
#endif

#define VEYL_FRAMEWORK_ABI_MAJOR 1u
#define VEYL_FRAMEWORK_ABI_MINOR 1u

#define VEYL_PLUGIN_ABI_VERSION 1u

#define VEYL_RELOAD_FLAG_NONE 0u
#define VEYL_RELOAD_ALLOW_INTERFACE_CHANGE (1u << 0)

#define VEYL_ORIGIN_HOST 0u
#define VEYL_ORIGIN_USER 1u

enum {
    VEYL_VALUE_NONE = 0,
    VEYL_VALUE_BOOL = 1,
    VEYL_VALUE_I64 = 2,
    VEYL_VALUE_F64 = 3,
    VEYL_VALUE_STRING = 4,
    VEYL_VALUE_HANDLE = 5
};

typedef struct VeylValue {
    uint32_t type;
    uint32_t reserved;
    union {
        uint8_t b;
        int64_t i;
        double f;
        VeylStr s;
        VeylHandle h;
    } as;
} VeylValue;

/* Event args and nested strings are borrowed for the callback. Copy before
   returning to retain them. A user event's revision is per interaction and
   slot is UINT32_MAX. A change callback reports its slot and slot revision. */
typedef struct VeylEvent {
    uint32_t struct_size;
    uint32_t event_id;
    VeylInstance instance;
    uint32_t slot;
    uint32_t origin;
    uint64_t revision;
    const VeylValue* args;
    uint32_t arg_count;
    uint32_t reserved;
} VeylEvent;

/* Data table 1.0. Replace a keyed list of flat records in one transaction.
   Supply the exact component interface hash, key field name and fields in
   declaration order. The row-major array has row_count * field_count cells.
   All bytes and strings are borrowed only until set_list returns. NULL values
   is allowed for an empty list. VEYL_VALUE_NONE represents an absent optional.
   One call accepts up to 262144 cells and 16 MiB of field name and string
   bytes in total. Keys are non-optional i64 or UTF-8 strings. */
#define VEYL_DATA_ABI_MAJOR 1u
#define VEYL_DATA_ABI_MINOR 0u

typedef struct VeylListDesc {
    uint32_t struct_size;
    uint32_t field_count;
    uint64_t interface_hash;
    size_t row_count;
    const VeylValue* values;
    VeylStr key;
} VeylListDesc;

typedef struct VeylDataApi {
    VeylApiHeader header;
    VeylStatus (*set_list)(VeylInstance inst, uint32_t slot, const VeylListDesc* desc, uint64_t* out_rev);
} VeylDataApi;

typedef struct VeylMountDesc {
    uint32_t struct_size;
    uint32_t theme_index;
    uint8_t mode_bits;
    uint8_t pad0;
    uint16_t pad1;
    uint32_t reserved;
} VeylMountDesc;

typedef struct VeylReloadReport {
    uint32_t struct_size;
    uint32_t preserved_slots;
    uint32_t reset_slots;
    uint32_t dropped_slots;
    uint64_t new_interface_hash;
} VeylReloadReport;

typedef struct VeylPluginEvent {
    uint32_t kind;
    uint32_t pad0;
    uint64_t node_raw;
    int64_t a;
    int64_t b;
    float f0;
    float f1;
} VeylPluginEvent;

typedef struct VeylPluginOutcome {
    uint8_t handled;
    uint8_t pad0;
    uint16_t pad1;
    int32_t emit_slot;
    int64_t emit_i64;
} VeylPluginOutcome;

typedef void (*VeylPluginAttachFn)(void* user_data, uint64_t node_raw);
typedef VeylPluginOutcome (*VeylPluginEventFn)(void* user_data, const VeylPluginEvent* ev);
typedef void (*VeylPluginDetachFn)(void* user_data, uint64_t node_raw);

typedef struct VeylPluginDesc {
    uint32_t struct_size;
    uint32_t abi_version;
    void* user_data;
    VeylPluginAttachFn on_attach;
    VeylPluginEventFn on_event;
    VeylPluginDetachFn on_detach;
} VeylPluginDesc;

typedef struct VeylFrameworkApi {
    VeylApiHeader header;
    VeylStatus (*bundle_load)(VeylApp app, VeylBytes bytes, VeylBundle* out_bundle);
    VeylStatus (*bundle_reload)(VeylApp app, VeylBundle bundle, VeylBytes bytes, uint32_t flags, VeylReloadReport* out_report);
    VeylStatus (*component_find)(VeylBundle bundle, VeylStr qualified_name, uint64_t interface_hash, VeylComponent* out_component);
    VeylStatus (*mount)(VeylWindow window, VeylComponent component, const VeylMountDesc* desc, VeylInstance* out_instance);
    VeylStatus (*unmount)(VeylInstance instance);
    VeylStatus (*batch_begin)(VeylApp app);
    VeylStatus (*batch_commit)(VeylApp app);
    VeylStatus (*batch_abort)(VeylApp app);
    VeylStatus (*set_bool)(VeylInstance inst, uint32_t slot, uint8_t value, uint64_t* out_rev);
    VeylStatus (*get_bool)(VeylInstance inst, uint32_t slot, uint8_t* out_value, uint64_t* out_rev);
    VeylStatus (*set_i64)(VeylInstance inst, uint32_t slot, int64_t value, uint64_t* out_rev);
    VeylStatus (*get_i64)(VeylInstance inst, uint32_t slot, int64_t* out_value, uint64_t* out_rev);
    VeylStatus (*set_f64)(VeylInstance inst, uint32_t slot, double value, uint64_t* out_rev);
    VeylStatus (*get_f64)(VeylInstance inst, uint32_t slot, double* out_value, uint64_t* out_rev);
    VeylStatus (*set_string)(VeylInstance inst, uint32_t slot, VeylStr value, uint64_t* out_rev);
    VeylStatus (*get_string)(VeylInstance inst, uint32_t slot, char* buf, size_t cap, size_t* out_len, uint64_t* out_rev);
    VeylStatus (*on)(VeylInstance inst, uint32_t event_id, const VeylCallback* cb, VeylSub* out_sub);
    VeylStatus (*on_change)(VeylInstance inst, uint32_t slot, const VeylCallback* cb, VeylSub* out_sub);
    VeylStatus (*off)(VeylSub sub);
    VeylStatus (*set_theme)(VeylInstance inst, uint32_t theme_index, uint8_t mode_bits);
    VeylStatus (*plugin_register)(VeylApp app, VeylStr qualified_name, const VeylPluginDesc* desc, VeylPlugin* out_plugin);
} VeylFrameworkApi;

#ifdef __cplusplus
}
#endif

#endif /* VEYL_FRAMEWORK_H */
