"""Check Validate's specialization diagnostics against this checkout, including absent optionals."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib

# Rule, valid type and value, invalid type and value. Each is also checked on an absent optional.
RULES = [
    ("Length { min: 1, max: 3 }", "String", 'String.from("a")', "i32", "1"),
    ("TrimmedLength { min: 1, max: 3 }", "String", 'String.from("a")', "i64", "1"),
    ("NonBlank", "String", 'String.from("a")', "bool", "true"),
    ('OneOf { values: "a|b" }', "String", 'String.from("a")', "f64", "1.0"),
    ("Email", "String", 'String.from("a@b.co")', "u8", "1"),
    ("Positive", "u32", "1", "String", 'String.from("1")'),
    ("Range { min: 1, max: 3 }", "i32", "1", "f64", "1.0"),
    ("FloatRange { min: 1.0, max: 3.0 }", "f32", "1.0", "i64", "1"),
]


def source(rule: str, field_type: str, value: str) -> str:
    return f'''module main;
import std::string::String;
import validate;

struct Input {{
    @validate::{rule}
    pub probe: {field_type};
}}

fn main(): i32 {{
    let row = Input {{ probe: {value} }};
    return if (validate::validate_fields(&row).is_empty()) {{ 0 }} else {{ 1 }};
}}
'''


def cases():
    for rule, valid_type, value, bad_type, bad_value in RULES:
        name = rule.split()[0]
        for optional in ("", "?"):
            yield name, "valid " + valid_type + optional, source(
                rule, valid_type + optional, "null" if optional else value
            ), True
            yield name, "invalid " + bad_type + optional, source(
                rule, bad_type + optional, "null" if optional else bad_value
            ), False
        if "min:" in rule:
            swapped = rule.replace("min: 1", "min: 4")
            yield name, "inverted bounds", source(swapped, valid_type + "?", "null"), False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agni", help="Agni executable (default: AGNI_BIN, AGNI, then agni on PATH)")
    parser.add_argument("--package", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    requested = args.agni if args.agni is not None else os.environ.get("AGNI_BIN") or os.environ.get("AGNI") or "agni"
    selected = shutil.which(requested)
    if not selected:
        print(f"Agni executable not found: {requested!r}", file=sys.stderr)
        return 2
    agni = str(Path(selected).absolute())
    root = args.package.resolve()
    version = tomllib.loads((root / "agni.toml").read_text(encoding="utf-8"))["package"]["version"]
    failures = 0
    with tempfile.TemporaryDirectory(prefix="validate-check-") as temp:
        folder = Path(temp)
        entry = folder / "main.agni"
        plan = folder / "plan.toml"
        plan.write_text(f'''schema_version = 2
entry_package = "rules"
profiles = ["dev"]
[[packages]]
id = "rules"
name = "rules"
version = "0.1.0"
root = "{folder.as_posix()}"
source_root = "."
entry = "main.agni"
dependencies = {{ validate = "validate" }}
[[packages]]
id = "validate"
name = "validate"
version = "{version}"
root = "{root.as_posix()}"
source_root = "src"
entry = "src/lib.agni"
''', encoding="utf-8")
        print("Checking", root, "with", agni)
        binary = folder / ("probe.exe" if os.name == "nt" else "probe")
        for case, (name, label, text, valid) in enumerate(cases()):
            entry.write_text(text, encoding="utf-8")
            # Read the same package twice to exercise both creation and reuse of
            # the dependency snapshot. A full build must agree with both checks.
            for phase in ("cold check", "warm check", "build"):
                build = phase == "build"
                cache = folder / ("build-cache" if build else f"check-{case}")
                cmd = [agni, "build" if build else "check", str(entry),
                       "--source-plan", str(plan), "--cache-root", str(cache),
                       "--no-daemon", "--color=never"]
                if build:
                    cmd.extend(["-o", str(binary), "-j", "1"])
                result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        text=True, encoding="utf-8")
                if valid:
                    ok = result.returncode == 0 and (not build or subprocess.run([binary]).returncode == 0)
                else:
                    ok = (result.returncode != 0 and "E0835" in result.stdout
                          and f"static_assert failed: @{name} " in result.stdout)
                print(name, label, phase, "ok" if ok else "FAILED", result.returncode,
                      result.stdout.strip(), flush=True)
                failures += int(not ok)
    return int(failures != 0)


if __name__ == "__main__":
    raise SystemExit(main())
