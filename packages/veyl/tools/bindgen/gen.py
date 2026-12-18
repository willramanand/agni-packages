#!/usr/bin/env python3
"""Deterministic metadata-driven veneer generator for Veyl (C11, C++17, Agni)."""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
from typing import Any

IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
QUALIFIED_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*$")
HEX_HASH_RE = re.compile(r"^0[xX][0-9a-fA-F]{1,16}$")

VALID_KINDS = ("state", "prop", "derived", "list")
VALID_TYPES = ("bool", "i64", "f64", "string")
WRITABLE_KINDS = ("state", "prop")

RESERVED_WORDS = frozenset(
    {
        # C11 / C++17
        "alignas", "alignof", "and", "and_eq", "asm", "auto", "bitand", "bitor",
        "bool", "break", "case", "catch", "char", "char16_t", "char32_t", "class",
        "compl", "const", "constexpr", "const_cast", "continue", "decltype",
        "default", "delete", "do", "double", "dynamic_cast", "else", "enum",
        "explicit", "export", "extern", "false", "float", "for", "friend", "goto",
        "if", "inline", "int", "long", "mutable", "namespace", "new", "noexcept",
        "not", "not_eq", "nullptr", "operator", "or", "or_eq", "private",
        "protected", "public", "register", "reinterpret_cast", "restrict",
        "return", "short", "signed", "sizeof", "static", "static_assert",
        "static_cast", "struct", "switch", "template", "this", "thread_local",
        "throw", "true", "try", "typedef", "typeid", "typename", "union",
        "unsigned", "using", "virtual", "void", "volatile", "wchar_t", "while",
        "xor", "xor_eq", "_Alignas", "_Alignof", "_Atomic", "_Bool", "_Complex",
        "_Generic", "_Imaginary", "_Noreturn", "_Static_assert", "_Thread_local",
        # Agni
        "as", "assert", "c", "discard", "err", "fails", "fn", "from", "impl",
        "import", "in", "let", "linear", "match", "module", "move", "null", "ok",
        "own", "pub", "ref", "self", "Self", "test", "type", "unsafe", "var",
        # Generator collision guard
        "find", "mount", "raw", "take", "release", "set_theme",
    }
)


class ValidationError(ValueError):
    """Raised when component metadata fails strict validation."""


def _validate_ident(name: Any, context: str) -> str:
    if not isinstance(name, str) or not IDENT_RE.match(name):
        raise ValidationError(f"{context}: invalid identifier {name!r}")
    if name in RESERVED_WORDS:
        raise ValidationError(f"{context}: reserved identifier {name!r}")
    return name


def _parse_u32(val: Any, context: str) -> int:
    if isinstance(val, bool) or not isinstance(val, int) or val < 0 or val > 0xFFFF_FFFF:
        raise ValidationError(f"{context}: expected uint32, got {val!r}")
    return val


def _parse_u64_hash(val: Any) -> int:
    if isinstance(val, bool):
        raise ValidationError("interface_hash must not be bool")
    if isinstance(val, int):
        if 0 <= val <= 0xFFFF_FFFF_FFFF_FFFF:
            return val
        raise ValidationError(f"interface_hash out of u64 range: {val}")
    if isinstance(val, str) and HEX_HASH_RE.match(val):
        return int(val, 16)
    raise ValidationError(f"interface_hash must be u64 int or 0x.. hex string, got {val!r}")


def validate_metadata(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValidationError("root must be a JSON object")
    fmt = data.get("format")
    if isinstance(fmt, bool) or fmt != 1:
        raise ValidationError(f"unsupported metadata format {fmt!r}; expected 1")

    allowed_top = {"format", "component", "interface_hash", "slots", "events", "themes"}
    unknown_top = set(data.keys()) - allowed_top
    if unknown_top:
        raise ValidationError(f"unknown top-level fields: {sorted(unknown_top)}")

    comp = data.get("component")
    if not isinstance(comp, str) or not QUALIFIED_RE.match(comp):
        raise ValidationError(f"invalid component qualified name: {comp!r}")
    segments = comp.split(".")
    for idx, seg in enumerate(segments):
        if seg in RESERVED_WORDS:
            raise ValidationError(f"component segment {idx} uses reserved word {seg!r}")

    iface_hash = _parse_u64_hash(data.get("interface_hash"))

    raw_slots = data.get("slots")
    if not isinstance(raw_slots, list):
        raise ValidationError("slots must be an array")
    seen_slot_ids: set[int] = set()
    seen_slot_names: set[str] = set()
    slots: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_slots):
        if not isinstance(item, dict):
            raise ValidationError(f"slots[{idx}] must be an object")
        unknown = set(item.keys()) - {"id", "name", "kind", "type"}
        if unknown:
            raise ValidationError(f"slots[{idx}] has unknown fields: {sorted(unknown)}")
        sid = _parse_u32(item.get("id"), f"slots[{idx}].id")
        sname = _validate_ident(item.get("name"), f"slots[{idx}].name")
        skind = item.get("kind")
        stype = item.get("type")
        if skind not in VALID_KINDS:
            raise ValidationError(f"slots[{idx}].kind invalid: {skind!r}")
        if stype not in VALID_TYPES:
            raise ValidationError(f"slots[{idx}].type invalid: {stype!r}")
        if sid in seen_slot_ids:
            raise ValidationError(f"duplicate slot id {sid}")
        if sname in seen_slot_names:
            raise ValidationError(f"duplicate slot name {sname!r}")
        seen_slot_ids.add(sid)
        seen_slot_names.add(sname)
        slots.append({"id": sid, "name": sname, "kind": skind, "type": stype})

    raw_events = data.get("events")
    if not isinstance(raw_events, list):
        raise ValidationError("events must be an array")
    seen_event_ids: set[int] = set()
    seen_event_names: set[str] = set()
    events: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_events):
        if not isinstance(item, dict):
            raise ValidationError(f"events[{idx}] must be an object")
        unknown = set(item.keys()) - {"id", "name", "args"}
        if unknown:
            raise ValidationError(f"events[{idx}] has unknown fields: {sorted(unknown)}")
        eid = _parse_u32(item.get("id"), f"events[{idx}].id")
        ename = _validate_ident(item.get("name"), f"events[{idx}].name")
        if eid in seen_event_ids:
            raise ValidationError(f"duplicate event id {eid}")
        if ename in seen_event_names:
            raise ValidationError(f"duplicate event name {ename!r}")
        seen_event_ids.add(eid)
        seen_event_names.add(ename)
        raw_args = item.get("args", [])
        if not isinstance(raw_args, list):
            raise ValidationError(f"events[{idx}].args must be an array")
        args: list[dict[str, str]] = []
        seen_arg_names: set[str] = set()
        for aidx, arg in enumerate(raw_args):
            if not isinstance(arg, dict):
                raise ValidationError(f"events[{idx}].args[{aidx}] must be an object")
            aname = _validate_ident(arg.get("name"), f"events[{idx}].args[{aidx}].name")
            atype = arg.get("type")
            if atype not in VALID_TYPES:
                raise ValidationError(f"events[{idx}].args[{aidx}].type invalid: {atype!r}")
            if aname in seen_arg_names:
                raise ValidationError(f"duplicate arg name {aname!r} in event {ename!r}")
            seen_arg_names.add(aname)
            args.append({"name": aname, "type": atype})
        events.append({"id": eid, "name": ename, "args": args})

    raw_themes = data.get("themes", [])
    if not isinstance(raw_themes, list):
        raise ValidationError("themes must be an array")
    seen_theme_ids: set[int] = set()
    seen_theme_names: set[str] = set()
    themes: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_themes):
        if not isinstance(item, dict):
            raise ValidationError(f"themes[{idx}] must be an object")
        tid = _parse_u32(item.get("id"), f"themes[{idx}].id")
        tname = _validate_ident(item.get("name"), f"themes[{idx}].name")
        if tid in seen_theme_ids:
            raise ValidationError(f"duplicate theme id {tid}")
        if tname in seen_theme_names:
            raise ValidationError(f"duplicate theme name {tname!r}")
        seen_theme_ids.add(tid)
        seen_theme_names.add(tname)
        themes.append({"id": tid, "name": tname})

    slots.sort(key=lambda s: s["id"])
    events.sort(key=lambda e: e["id"])
    themes.sort(key=lambda t: t["id"])

    return {
        "component": comp,
        "segments": segments,
        "interface_hash": iface_hash,
        "slots": slots,
        "events": events,
        "themes": themes,
    }


def _to_snake(name: str) -> str:
    s1 = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    return s1.replace(".", "_").lower()


def emit_c(meta: dict[str, Any]) -> str:
    prefix = "_".join(_to_snake(seg) for seg in meta["segments"])
    upper = prefix.upper()
    guard = f"VEYL_GEN_{upper}_H"
    hash_hex = f"0x{meta['interface_hash']:016x}ULL"
    comp = meta["component"]

    lines: list[str] = [
        f"/* Generated by veyl bindgen (format=1) for {comp}. Do not edit. */",
        f"#ifndef {guard}",
        f"#define {guard}",
        "",
        "#include <stddef.h>",
        "#include <stdint.h>",
        '#include "veyl/veyl_framework.h"',
        "",
        "#ifdef __cplusplus",
        'extern "C" {',
        "#endif",
        "",
        f'#define VEYL_COMP_{upper}_NAME "{comp}"',
        f"#define VEYL_COMP_{upper}_NAME_LEN {len(comp.encode('utf-8'))}u",
        f"#define VEYL_COMP_{upper}_HASH {hash_hex}",
        "",
    ]

    if meta["slots"]:
        lines.append("enum {")
        for idx, slot in enumerate(meta["slots"]):
            comma = "," if idx + 1 < len(meta["slots"]) else ""
            lines.append(f"    VEYL_{upper}_SLOT_{slot['name'].upper()} = {slot['id']}u{comma}")
        lines.append("};")
        lines.append("")

    if meta["events"]:
        lines.append("enum {")
        for idx, ev in enumerate(meta["events"]):
            comma = "," if idx + 1 < len(meta["events"]) else ""
            lines.append(f"    VEYL_{upper}_EVENT_{ev['name'].upper()} = {ev['id']}u{comma}")
        lines.append("};")
        lines.append("")

    lines.extend(
        [
            f"static inline VeylStatus veyl_{prefix}_find(",
            "    const VeylFrameworkApi* fw,",
            "    VeylBundle bundle,",
            "    VeylComponent* out_comp",
            ") {",
            f"    const VeylStr qname = {{ VEYL_COMP_{upper}_NAME, (size_t)VEYL_COMP_{upper}_NAME_LEN }};",
            f"    return fw->component_find(bundle, qname, (uint64_t)VEYL_COMP_{upper}_HASH, out_comp);",
            "}",
            "",
            f"static inline VeylStatus veyl_{prefix}_mount(",
            "    const VeylFrameworkApi* fw,",
            "    VeylWindow win,",
            "    VeylComponent comp,",
            "    const VeylMountDesc* desc,",
            "    VeylInstance* out_inst",
            ") {",
            "    return fw->mount(win, comp, desc, out_inst);",
            "}",
            "",
            f"static inline VeylStatus veyl_{prefix}_mount_from(",
            "    const VeylEngineApi* eng,",
            "    const VeylFrameworkApi* fw,",
            "    VeylWindow win,",
            "    VeylBundle bundle,",
            "    const VeylMountDesc* desc,",
            "    VeylInstance* out_inst",
            ") {",
            "    VeylComponent comp = 0;",
            f"    VeylStatus st = veyl_{prefix}_find(fw, bundle, &comp);",
            "    if (st != VEYL_OK) { return st; }",
            f"    st = veyl_{prefix}_mount(fw, win, comp, desc, out_inst);",
            "    (void)eng->handle_release(comp);",
            "    return st;",
            "}",
            "",
        ]
    )

    c_scalar_get = {
        "bool": ("uint8_t*", "get_bool"),
        "i64": ("int64_t*", "get_i64"),
        "f64": ("double*", "get_f64"),
    }
    c_scalar_set = {
        "bool": ("uint8_t", "set_bool"),
        "i64": ("int64_t", "set_i64"),
        "f64": ("double", "set_f64"),
        "string": ("VeylStr", "set_string"),
    }

    for slot in meta["slots"]:
        if slot["kind"] == "list":
            continue
        sname = slot["name"]
        sid_macro = f"VEYL_{upper}_SLOT_{sname.upper()}"
        stype = slot["type"]
        if stype == "string":
            lines.extend(
                [
                    f"static inline VeylStatus veyl_{prefix}_get_{sname}(",
                    "    const VeylFrameworkApi* fw,",
                    "    VeylInstance inst,",
                    "    char* buf,",
                    "    size_t cap,",
                    "    size_t* out_len,",
                    "    uint64_t* out_rev",
                    ") {",
                    f"    return fw->get_string(inst, {sid_macro}, buf, cap, out_len, out_rev);",
                    "}",
                    "",
                ]
            )
        else:
            out_ty, fn_name = c_scalar_get[stype]
            lines.extend(
                [
                    f"static inline VeylStatus veyl_{prefix}_get_{sname}(",
                    "    const VeylFrameworkApi* fw,",
                    "    VeylInstance inst,",
                    f"    {out_ty} out_val,",
                    "    uint64_t* out_rev",
                    ") {",
                    f"    return fw->{fn_name}(inst, {sid_macro}, out_val, out_rev);",
                    "}",
                    "",
                ]
            )

        if slot["kind"] in WRITABLE_KINDS:
            in_ty, fn_name = c_scalar_set[stype]
            lines.extend(
                [
                    f"static inline VeylStatus veyl_{prefix}_set_{sname}(",
                    "    const VeylFrameworkApi* fw,",
                    "    VeylInstance inst,",
                    f"    {in_ty} value,",
                    "    uint64_t* out_rev",
                    ") {",
                    f"    return fw->{fn_name}(inst, {sid_macro}, value, out_rev);",
                    "}",
                    "",
                ]
            )

    lines.extend(["#ifdef __cplusplus", "}", "#endif", "", f"#endif /* {guard} */", ""])
    return "\n".join(lines)


def emit_cpp(meta: dict[str, Any]) -> str:
    comp = meta["component"]
    segments = meta["segments"]
    ns_parts = segments[:-1]
    cls_name = segments[-1]
    hash_hex = f"0x{meta['interface_hash']:016x}ULL"

    lines: list[str] = [
        f"// Generated by veyl bindgen (format=1) for {comp}. Do not edit.",
        "#pragma once",
        "",
        "#include <cstdint>",
        "#include <functional>",
        "#include <string>",
        "#include <string_view>",
        "#include <utility>",
        '#include "veyl.hpp"',
        "",
    ]

    for ns in ns_parts:
        lines.append(f"namespace {ns} {{")
    if ns_parts:
        lines.append("")

    lines.extend(
        [
            f"class {cls_name} final {{",
            "public:",
            f'    static constexpr const char* kComponentName = "{comp}";',
            f"    static constexpr uint64_t kInterfaceHash = {hash_hex};",
            "",
            "    enum class Slot : uint32_t {",
        ]
    )
    for slot in meta["slots"]:
        lines.append(f"        {slot['name']} = {slot['id']}u,")
    lines.extend(["    };", "", "    enum class Event : uint32_t {"])
    for ev in meta["events"]:
        lines.append(f"        {ev['name']} = {ev['id']}u,")
    lines.extend(
        [
            "    };",
            "",
            f"    explicit {cls_name}(::veyl::Instance inst) noexcept : inst_(std::move(inst)) {{}}",
            "",
            "    static ::veyl::Result<::veyl::Component> find(const ::veyl::Bundle& bundle) noexcept {",
            "        return bundle.find_component(kComponentName, kInterfaceHash);",
            "    }",
            "",
            f"    static ::veyl::Result<{cls_name}> mount(",
            "        const ::veyl::Window& window,",
            "        const ::veyl::Component& comp,",
            "        const VeylMountDesc* desc = nullptr",
            "    ) noexcept {",
            "        auto r = ::veyl::Instance::mount(window, comp, desc);",
            f"        if (!r) {{ return ::veyl::Result<{cls_name}>::err(r.status()); }}",
            f"        return ::veyl::Result<{cls_name}>::ok({cls_name}(std::move(r).take()));",
            "    }",
            "",
            f"    static ::veyl::Result<{cls_name}> mount(",
            "        const ::veyl::Window& window,",
            "        const ::veyl::Bundle& bundle,",
            "        const VeylMountDesc* desc = nullptr",
            "    ) noexcept {",
            "        auto cr = find(bundle);",
            f"        if (!cr) {{ return ::veyl::Result<{cls_name}>::err(cr.status()); }}",
            "        return mount(window, cr.value(), desc);",
            "    }",
            "",
            "    const ::veyl::Instance& raw() const noexcept { return inst_; }",
            "    ::veyl::Instance& raw() noexcept { return inst_; }",
            "    ::veyl::Instance take() && noexcept { return std::move(inst_); }",
            "",
            "    ::veyl::Result<void> set_theme(uint32_t theme_index, uint8_t mode_bits = 0) noexcept {",
            "        return inst_.set_theme(theme_index, mode_bits);",
            "    }",
            "",
        ]
    )

    cpp_types = {
        "bool": ("bool", "get_bool", "set_bool"),
        "i64": ("int64_t", "get_i64", "set_i64"),
        "f64": ("double", "get_f64", "set_f64"),
        "string": ("std::string", "get_string", "set_string"),
    }

    for slot in meta["slots"]:
        if slot["kind"] == "list":
            continue
        sname = slot["name"]
        ret_t, getter, setter = cpp_types[slot["type"]]
        lines.append(
            f"    ::veyl::Result<{ret_t}> get_{sname}(uint64_t* out_rev = nullptr) const noexcept {{"
        )
        lines.append(
            f"        return inst_.{getter}(static_cast<uint32_t>(Slot::{sname}), out_rev);"
        )
        lines.append("    }")
        if slot["kind"] in WRITABLE_KINDS:
            arg_t = "std::string_view" if slot["type"] == "string" else ret_t
            lines.append(
                f"    ::veyl::Result<void> set_{sname}({arg_t} value, uint64_t* out_rev = nullptr) noexcept {{"
            )
            lines.append(
                f"        return inst_.{setter}(static_cast<uint32_t>(Slot::{sname}), value, out_rev);"
            )
            lines.append("    }")
        lines.append(
            f"    ::veyl::Result<::veyl::Subscription> on_{sname}_change(std::function<void(const VeylEvent&)> cb) {{"
        )
        lines.append(
            f"        return inst_.on_change(static_cast<uint32_t>(Slot::{sname}), std::move(cb));"
        )
        lines.append("    }")
        lines.append("")

    for ev in meta["events"]:
        ename = ev["name"]
        lines.append(
            f"    ::veyl::Result<::veyl::Subscription> on_{ename}(std::function<void(const VeylEvent&)> cb) {{"
        )
        lines.append(
            f"        return inst_.on(static_cast<uint32_t>(Event::{ename}), std::move(cb));"
        )
        lines.append("    }")
        lines.append("")

    lines.extend(["private:", "    ::veyl::Instance inst_;", "};", ""])
    for ns in reversed(ns_parts):
        lines.append(f"}} // namespace {ns}")
    if ns_parts:
        lines.append("")
    return "\n".join(lines)


def emit_agni(meta: dict[str, Any]) -> str:
    comp = meta["component"]
    mod_name = "_".join(_to_snake(seg) for seg in meta["segments"])
    cls_name = meta["segments"][-1]
    hash_hex = f"0x{meta['interface_hash']:016x}"

    lines: list[str] = [
        f"// Generated by veyl bindgen (format=1) for {comp}. Do not edit.",
        f"module {mod_name};",
        "",
        "import veyl::Bundle;",
        "import veyl::Component;",
        "import veyl::Instance;",
        "import veyl::ModeFlags;",
        "import veyl::VeylError;",
        "import veyl::Window;",
        "import std::string::String;",
        "import std::string::StringView;",
        "",
        f'pub const COMPONENT_NAME: StringView = "{comp}";',
        f"pub const INTERFACE_HASH: u64 = {hash_hex};",
        "",
    ]

    if meta["slots"]:
        lines.append("pub c enum Slot: u32 {")
        for slot in meta["slots"]:
            lines.append(f"    {slot['name']} = {slot['id']},")
        lines.extend(["}", ""])

    if meta["events"]:
        lines.append("pub c enum Event: u32 {")
        for ev in meta["events"]:
            lines.append(f"    {ev['name']} = {ev['id']},")
        lines.extend(["}", ""])

    lines.extend(
        [
            f"pub struct {cls_name} {{",
            "    pub inst: Instance;",
            "}",
            "",
            f"pub fn {cls_name}.find(bundle: &Bundle): Component fails VeylError {{",
            "    return bundle.component_find(COMPONENT_NAME, INTERFACE_HASH);",
            "}",
            "",
            f"pub fn {cls_name}.mount(window: &Window, comp: &Component): {cls_name} fails VeylError {{",
            "    let inst = try window.mount(comp, null);",
            f"    return ok({cls_name} {{ inst: move inst }});",
            "}",
            "",
            f"pub fn {cls_name}.mount_from(window: &Window, bundle: &Bundle): {cls_name} fails VeylError {{",
            f"    let comp = try {cls_name}.find(bundle);",
            f"    return {cls_name}.mount(window, &comp);",
            "}",
            "",
            f"pub fn {cls_name}.release(self: Self) fails VeylError {{",
            f"    let {cls_name} {{ inst }} = move self;",
            "    return (move inst).release();",
            "}",
            "",
            f"pub fn {cls_name}.set_theme(self: &Self, theme_index: u32, modes: ModeFlags) fails VeylError {{",
            "    return self.inst.set_theme(theme_index, modes);",
            "}",
            "",
        ]
    )

    agni_types = {
        "bool": ("bool", "get_bool", "set_bool"),
        "i64": ("i64", "get_i64", "set_i64"),
        "f64": ("f64", "get_f64", "set_f64"),
        "string": ("String", "get_string", "set_string"),
    }

    for slot in meta["slots"]:
        if slot["kind"] == "list":
            continue
        sname = slot["name"]
        ret_t, getter, setter = agni_types[slot["type"]]
        lines.append(f"pub fn {cls_name}.get_{sname}(self: &Self): {ret_t} fails VeylError {{")
        lines.append(f"    return self.inst.{getter}(Slot.{sname}.raw());")
        lines.append("}")
        lines.append("")
        if slot["kind"] in WRITABLE_KINDS:
            arg_t = "StringView" if slot["type"] == "string" else ret_t
            lines.append(f"pub fn {cls_name}.set_{sname}(self: &Self, value: {arg_t}) fails VeylError {{")
            lines.append(f"    return self.inst.{setter}(Slot.{sname}.raw(), value);")
            lines.append("}")
            lines.append("")

    return "\n".join(lines)


def emit_csharp(meta: dict[str, Any]) -> str:
    comp = meta["component"]
    cls_name = meta["segments"][-1]
    hash_hex = f"0x{meta['interface_hash']:016x}"

    lines: list[str] = [
        f"// Generated by veyl bindgen (format=1) for {comp}. Do not edit.",
        "#nullable enable",
        "using System;",
        "using Veyl.Runtime;",
        "",
        "namespace Veyl.Generated",
        "{",
        f"    public sealed class {cls_name} : IDisposable",
        "    {",
        f'        public const string ComponentName = "{comp}";',
        f"        public const ulong InterfaceHash = {hash_hex}UL;",
        "",
    ]

    for slot in meta["slots"]:
        lines.append(f"        public const uint Slot_{slot['name']} = {slot['id']}u;")
    for ev in meta["events"]:
        lines.append(f"        public const uint Event_{ev['name']} = {ev['id']}u;")

    lines.extend(
        [
            "",
            "        public VeylInstance Raw { get; }",
            "",
            f"        public {cls_name}(VeylInstance instance)",
            "        {",
            "            Raw = instance ?? throw new ArgumentNullException(nameof(instance));",
            "        }",
            "",
            "        public static VeylComponent Find(IVeylHost host, VeylBundle bundle)",
            "            => VeylInstance.FindComponent(host, bundle, ComponentName, InterfaceHash);",
            "",
            f"        public static {cls_name} Mount(IVeylHost host, VeylWindow window, VeylComponent component)",
            f"            => new {cls_name}(VeylInstance.Mount(host, window, component));",
            "",
            f"        public static {cls_name} Mount(IVeylHost host, VeylWindow window, VeylBundle bundle)",
            "        {",
            "            using var comp = Find(host, bundle);",
            "            return Mount(host, window, comp);",
            "        }",
            "",
            "        public void SetTheme(uint themeIndex, byte modeBits = 0)",
            "            => Raw.SetTheme(themeIndex, modeBits);",
            "",
        ]
    )

    cs_types = {
        "bool": ("bool", "GetBool", "SetBool"),
        "i64": ("long", "GetI64", "SetI64"),
        "f64": ("double", "GetF64", "SetF64"),
        "string": ("string", "GetString", "SetString"),
    }

    for slot in meta["slots"]:
        if slot["kind"] == "list":
            continue
        sname = slot["name"]
        ret_t, getter, setter = cs_types[slot["type"]]
        lines.append(f"        public {ret_t} Get_{sname}() => Raw.{getter}(Slot_{sname});")
        if slot["kind"] in WRITABLE_KINDS:
            lines.append(f"        public void Set_{sname}({ret_t} value) => Raw.{setter}(Slot_{sname}, value);")
        lines.append("")

    lines.extend(
        [
            "        public void Dispose() => Raw.Dispose();",
            "    }",
            "}",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Veyl component veneer generator")
    parser.add_argument("--meta", required=True, help="Path to *.meta.json")
    parser.add_argument("--lang", required=True, choices=["c", "cpp", "agni", "csharp"], help="Target language")
    parser.add_argument("--out", required=True, help="Output file path")
    args = parser.parse_args(argv)

    meta_path = pathlib.Path(args.meta)
    try:
        raw = json.loads(meta_path.read_text(encoding="utf-8"))
        meta = validate_metadata(raw)
    except (OSError, json.JSONDecodeError, ValidationError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.lang == "c":
        rendered = emit_c(meta)
    elif args.lang == "cpp":
        rendered = emit_cpp(meta)
    elif args.lang == "agni":
        rendered = emit_agni(meta)
    else:
        rendered = emit_csharp(meta)

    out_path = pathlib.Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
