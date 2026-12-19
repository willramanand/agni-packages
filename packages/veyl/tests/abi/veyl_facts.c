#include <stddef.h>
#include "veyl/veyl.h"
#include "veyl/veyl_framework.h"

_Static_assert(sizeof(VeylHandle) == 8, "VeylHandle == 8");
_Static_assert(sizeof(VeylStatus) == 4, "VeylStatus == 4");

_Static_assert(sizeof(VeylApiHeader) == 24, "VeylApiHeader == 24");
_Static_assert(offsetof(VeylApiHeader, caps) == 16, "caps off");

_Static_assert(sizeof(VeylStr) == 16, "VeylStr == 16");
_Static_assert(offsetof(VeylStr, len) == 8, "len off");
_Static_assert(sizeof(VeylBytes) == 16, "VeylBytes == 16");

_Static_assert(sizeof(VeylDiag) == 32, "VeylDiag == 32");
_Static_assert(offsetof(VeylDiag, status) == 4, "diag.status");
_Static_assert(offsetof(VeylDiag, code) == 8, "diag.code");
_Static_assert(offsetof(VeylDiag, serial) == 16, "diag.serial");
_Static_assert(offsetof(VeylDiag, col) == 28, "diag.col");

_Static_assert(sizeof(VeylAppDesc) == 24, "VeylAppDesc == 24");
_Static_assert(offsetof(VeylAppDesc, flags) == 8, "app_desc.flags");
_Static_assert(offsetof(VeylAppDesc, max_timers) == 20, "app_desc.max_timers");

_Static_assert(sizeof(VeylWindowDesc) == 48, "VeylWindowDesc == 48");
_Static_assert(offsetof(VeylWindowDesc, title) == 32, "window_desc.title");

_Static_assert(sizeof(VeylWaitSource) == 24, "VeylWaitSource == 24");
_Static_assert(offsetof(VeylWaitSource, value) == 8, "wait.value");
_Static_assert(offsetof(VeylWaitSource, flags) == 20, "wait.flags");

_Static_assert(sizeof(VeylCallback) == 40, "VeylCallback == 40");
_Static_assert(offsetof(VeylCallback, fn) == 8, "cb.fn");
_Static_assert(offsetof(VeylCallback, ud1) == 16, "cb.ud1");
_Static_assert(offsetof(VeylCallback, drop) == 32, "cb.drop");

_Static_assert(sizeof(VeylValue) == 24, "VeylValue == 24");
_Static_assert(offsetof(VeylValue, as) == 8, "value.as");

_Static_assert(sizeof(VeylEvent) == 48, "VeylEvent == 48");
_Static_assert(offsetof(VeylEvent, instance) == 8, "event.instance");
_Static_assert(offsetof(VeylEvent, revision) == 24, "event.revision");
_Static_assert(offsetof(VeylEvent, args) == 32, "event.args");
_Static_assert(offsetof(VeylEvent, arg_count) == 40, "event.arg_count");

_Static_assert(sizeof(VeylMountDesc) == 16, "VeylMountDesc == 16");
_Static_assert(offsetof(VeylMountDesc, mode_bits) == 8, "mount.mode_bits");

_Static_assert(sizeof(VeylReloadReport) == 24, "VeylReloadReport == 24");
_Static_assert(offsetof(VeylReloadReport, new_interface_hash) == 16, "reload.hash");

_Static_assert(sizeof(VeylPluginEvent) == 40, "VeylPluginEvent == 40");
_Static_assert(sizeof(VeylPluginOutcome) == 16, "VeylPluginOutcome == 16");
_Static_assert(sizeof(VeylPluginDesc) == 40, "VeylPluginDesc == 40");
_Static_assert(offsetof(VeylPluginDesc, on_detach) == 32, "plugin_desc.on_detach");
_Static_assert(sizeof(VeylFrameworkApi) == 192, "VeylFrameworkApi == 192");

_Static_assert(sizeof(VeylEngineApi) == 136, "VeylEngineApi == 136");
_Static_assert(offsetof(VeylDebugApi, activate) == 40, "preserve Debug 1.0 prefix");
_Static_assert(sizeof(VeylDebugApi) == 48, "VeylDebugApi == 48");
_Static_assert(sizeof(VeylValueDesc) == 32, "VeylValueDesc == 32");
_Static_assert(sizeof(VeylPatchDesc) == 56, "VeylPatchDesc == 56");
_Static_assert(sizeof(VeylRangeDesc) == 72, "VeylRangeDesc == 72");
_Static_assert(sizeof(VeylRangeInfo) == 48, "VeylRangeInfo == 48");
_Static_assert(sizeof(VeylDataApi) == 56, "VeylDataApi == 56");
_Static_assert(offsetof(VeylDataApi, set_value) == 32, "data v1.0 prefix");
_Static_assert(offsetof(VeylDataApi, patch) == 40, "data.patch");
_Static_assert(offsetof(VeylDataApi, read_range) == 48, "data.read_range");
_Static_assert(offsetof(VeylDataApi, set_list) == 24, "data.set_list");
_Static_assert(sizeof(VeylListDesc) == 48, "VeylListDesc == 48");
_Static_assert(offsetof(VeylListDesc, interface_hash) == 8, "list.interface_hash");
_Static_assert(offsetof(VeylListDesc, values) == 24, "list.values");
_Static_assert(offsetof(VeylListDesc, key) == 32, "list.key");
