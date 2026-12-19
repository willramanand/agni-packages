#ifndef VEYL_H
#define VEYL_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#if defined(_WIN32)
#  if defined(VEYL_BUILD_DLL)
#    define VEYL_EXPORT __declspec(dllexport)
#  elif defined(VEYL_SHARED)
#    define VEYL_EXPORT __declspec(dllimport)
#  else
#    define VEYL_EXPORT
#  endif
#else
#  define VEYL_EXPORT __attribute__((visibility("default")))
#endif

#define VEYL_API_ENGINE 1u
#define VEYL_API_FRAMEWORK 2u
#define VEYL_API_DEBUG 3u
#define VEYL_API_DATA 4u

#define VEYL_DEBUG_ABI_MAJOR 1u
#define VEYL_DEBUG_ABI_MINOR 1u

#define VEYL_ENGINE_ABI_MAJOR 1u
#define VEYL_ENGINE_ABI_MINOR 0u

#define VEYL_CAP_PREVIEW (1ull << 0)

#define VEYL_APP_FLAG_NONE 0u
#define VEYL_APP_FLAG_HOST_DRIVEN (1u << 0)

#define VEYL_WINDOW_FLAG_NONE 0u
#define VEYL_WINDOW_FLAG_HIDDEN (1u << 0)
#define VEYL_WINDOW_FLAG_CLOSE_MANUAL (1u << 1)
#define VEYL_WINDOW_FLAG_EXTERNAL (1u << 2)

#define VEYL_WAIT_KIND_HANDLE 1u
#define VEYL_WAIT_KIND_FD 2u
#define VEYL_WAIT_FLAG_NEEDS_MSG_WAIT (1u << 0)

typedef uint64_t VeylHandle;
typedef VeylHandle VeylApp;
typedef VeylHandle VeylWindow;
typedef VeylHandle VeylSub;
typedef VeylHandle VeylPoster;
typedef VeylHandle VeylPlugin;
typedef VeylHandle VeylBundle;
typedef VeylHandle VeylComponent;
typedef VeylHandle VeylInstance;
typedef VeylHandle VeylModel;

#define VEYL_INVALID_HANDLE ((VeylHandle)0)

enum {
    VEYL_KIND_APP = 1,
    VEYL_KIND_WINDOW = 2,
    VEYL_KIND_SUB = 3,
    VEYL_KIND_POSTER = 4,
    VEYL_KIND_PLUGIN = 5,
    VEYL_KIND_BUNDLE = 16,
    VEYL_KIND_COMPONENT = 17,
    VEYL_KIND_INSTANCE = 18,
    VEYL_KIND_MODEL = 19
};

typedef int32_t VeylStatus;

enum {
    VEYL_OK = 0,
    VEYL_QUEUED = 1,
    VEYL_INVALID_ARGUMENT = -1,
    VEYL_STALE_HANDLE = -2,
    VEYL_WRONG_THREAD = -3,
    VEYL_VERSION_UNSUPPORTED = -4,
    VEYL_SCHEMA_MISMATCH = -5,
    VEYL_TYPE_MISMATCH = -6,
    VEYL_READ_ONLY = -7,
    VEYL_MISSING_IMPORT = -8,
    VEYL_UNSUPPORTED = -9,
    VEYL_BUDGET_EXHAUSTED = -10,
    VEYL_CALLBACK_FAILED = -11,
    VEYL_VM_FAILED = -12,
    VEYL_REENTRANT = -13,
    VEYL_BUFFER_TOO_SMALL = -14,
    VEYL_NOT_FOUND = -15,
    VEYL_BUSY = -16,
    VEYL_EDIT_ACTIVE = -17,
    VEYL_MODEL_INCONSISTENT = -18,
    VEYL_DUPLICATE_KEY = -19,
    VEYL_INVALID_UTF8 = -20,
    VEYL_NON_FINITE = -21,
    VEYL_BUNDLE_INVALID = -22,
    VEYL_APP_CLOSED = -23,
    VEYL_OUT_OF_MEMORY = -24,
    VEYL_INTERNAL = -25
};

typedef struct VeylApiHeader {
    uint32_t struct_size;
    uint32_t major;
    uint32_t minor;
    uint32_t reserved;
    uint64_t caps;
} VeylApiHeader;

typedef struct VeylStr {
    const char* ptr;
    size_t len;
} VeylStr;

typedef struct VeylBytes {
    const uint8_t* ptr;
    size_t len;
} VeylBytes;

typedef struct VeylDiag {
    uint32_t struct_size;
    int32_t status;
    uint32_t code;
    uint32_t source_index;
    uint64_t serial;
    uint32_t line;
    uint32_t col;
} VeylDiag;

typedef struct VeylAppDesc {
    uint32_t struct_size;
    uint32_t backend;
    uint32_t flags;
    uint32_t max_nodes_per_window;
    uint32_t max_windows;
    uint32_t max_timers;
} VeylAppDesc;

typedef struct VeylWindowDesc {
    uint32_t struct_size;
    uint32_t width;
    uint32_t height;
    uint32_t scale_num;
    uint32_t scale_den;
    uint32_t flags;
    uint32_t role;
    uint32_t reserved;
    VeylStr title;
} VeylWindowDesc;

typedef struct VeylWaitSource {
    uint32_t struct_size;
    uint32_t kind;
    uint64_t value;
    uint32_t deadline_ms;
    uint32_t flags;
} VeylWaitSource;

typedef VeylStatus (*VeylCallbackFn)(void* ud1, void* ud2, const void* event_or_null);
typedef void (*VeylDropFn)(void* ud1, void* ud2);
typedef void (*VeylPostFn)(void* ud1, void* ud2);

typedef struct VeylCallback {
    uint32_t struct_size;
    uint32_t reserved;
    VeylCallbackFn fn;
    void* ud1;
    void* ud2;
    VeylDropFn drop;
} VeylCallback;

typedef struct VeylEngineApi {
    VeylApiHeader header;
    const char* (*status_name)(VeylStatus status);
    VeylStatus (*handle_release)(VeylHandle handle);
    VeylStatus (*handle_clone)(VeylHandle handle, VeylHandle* out_clone);
    VeylStatus (*diag_get)(uint64_t serial_or_0, VeylDiag* out_diag, char* buf, size_t cap, size_t* out_needed);
    VeylStatus (*app_create)(const VeylAppDesc* desc, VeylApp* out_app);
    VeylStatus (*app_pump)(VeylApp app, uint32_t timeout_ms, uint32_t* out_flags);
    VeylStatus (*app_quit)(VeylApp app);
    VeylStatus (*app_wait_source)(VeylApp app, VeylWaitSource* out_source);
    VeylStatus (*window_create)(VeylApp app, const VeylWindowDesc* desc, VeylWindow* out_window);
    VeylStatus (*window_close)(VeylWindow window);
    VeylStatus (*poster_create)(VeylApp app, VeylPoster* out_poster);
    VeylStatus (*post)(VeylPoster poster, VeylPostFn fn, void* ud1, void* ud2, VeylDropFn drop);
    VeylStatus (*poster_release)(VeylPoster poster);
    VeylStatus (*debug_a11y_dump)(VeylWindow window, uint32_t mode, char* buf, size_t cap, size_t* out_needed);
} VeylEngineApi;

typedef struct VeylDebugApi {
    VeylApiHeader header;
    VeylStatus (*live_handle_count)(uint64_t* out_count);
    VeylStatus (*diag_count)(uint64_t* out_count);
    /* Debug 1.1. Activate the unique enabled control with this visible UTF-8
       label. Events become visible on the next pump after a successful commit. */
    VeylStatus (*activate)(VeylInstance instance, VeylStr label);
} VeylDebugApi;

VEYL_EXPORT VeylStatus veyl_get_api(uint32_t api, uint32_t major, uint32_t caller_size, const void** out);

#ifdef __cplusplus
}
#endif

#endif /* VEYL_H */
