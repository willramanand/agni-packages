#!/usr/bin/env python3
"""Verify first-party policy coverage. Only --agni runs formatter and lint checks."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from check_pins_and_locks import LOCKLESS_PROJECTS

STANDALONE = {"benchmarks/sql_runtime/main.agni", "benchmarks/sql_runtime/text.agni"}
FIRST_PARTY = {
    "import.unused": "error", "discard.needless": "error",
    "move.redundant-return": "error", "recursion.direct": "off",
    "unsafe.explicit-block": "off",
    "unused_private_declaration": "warn", "redundant_conversion": "warn",
    "unexplained_error_discard": "warn",
    "len_zero": "warn",
    "manual_null_default": "info",
    "collapsible_if": "info",
    "needless_bool_return": "info",
    "duplicate_guard_body": "info",
    "branch_assignment": "off",
    "else_after_exit": "info",
    "manual_try": "info",
    "redundant_result_rewrap": "off",
    "manual_ok_or": "off",
    "nested_success_path": "info",
    "collapsible_match": "off",
    "manual_index_loop": "info",
    "manual_while_range": "info",
    "manual_iterator_loop": "info",
    "reserve_after_new": "info",
    "adjacent_boolean_arguments": "info",
    "unnecessary_mutability": "warn", "redundant_binding": "warn",
    "constant_boolean_condition": "error", "identical_branch_bodies": "error",
    "shadowed_local": "warn", "redundant_borrow": "warn",
    "ambiguous_boolean_parameters": "warn", "allocation_in_loop": "info",
    "unnecessary_clone": "warn",
    "api_naming_type": "error", "api_naming_value": "error", "api_naming_const": "error",
    "missing_public_doc": "error", "public_internal_symbol": "error",
    "public_placeholder_parameter": "error", "unexplained_empty_error_arm": "error",
    "public_excessive_parameters": "warn", "raw_integer_discriminant": "warn",
}


@dataclass
class Project:
    directory: str
    name: str
    tests: list[str]
    target: str
    sdk: bool
    generated: list[str]


def git_files(*args: str) -> set[str]:
    data = subprocess.check_output(["git", "ls-files", "-z", *args], cwd=ROOT)
    return {path.decode("utf-8") for path in data.split(b"\0") if path}


def require(condition, message: str):
    if not condition:
        raise ValueError(message)


def exact(label: str, expected: set[str], actual: set[str]):
    if expected != actual:
        raise ValueError(f"{label}: missing {sorted(expected - actual)}, "
                         f"unexpected {sorted(actual - expected)}")


def inventory(root: Path, files: set[str], pending: set[str], working: bool):
    """Compare Git inputs with reviewed roots, program counts and generated files."""
    config = tomllib.loads((root / "scripts/package_policy.toml").read_text("utf-8"))
    expected, targets, generated = config["projects"], config["targets"], config["generated"]
    require(set(config) == {"projects", "targets", "generated"} and expected,
            "missing, empty or unknown scope in scripts/package_policy.toml")
    roots = set(expected)
    require((set(targets) | set(generated)) <= roots, "unknown target or generated project")
    manifests = {p for p in files if PurePosixPath(p).name == "agni.toml"}
    exact("project inventory", {d + "/agni.toml" for d in roots}, manifests)
    if pending:
        require(working and all(p.endswith(("/agni-lint.toml", "/agni-fmt.toml")) for p in pending),
                f"untracked configuration: {sorted(pending)}")
        print(f"WORKTREE pending policies={len(pending)}")
    policies = {p for p in files | pending if PurePosixPath(p).name in
                {"agni-lint.toml", "agni-fmt.toml"}}
    exact("policy inventory",
          {d + "/agni-lint.toml" for d in roots} | {d + "/agni-fmt.toml" for d in roots},
          policies)
    sources = {p for p in files if p.endswith(".agni")}
    for path in manifests | policies | sources:
        item = root / path
        require(item.is_file() and item.resolve() == item, f"missing or linked file: {path}")
    for path in sorted(sources & STANDALONE):
        print(f"OUTSIDE {path} (standalone SQL benchmark, no package manifest)")
    owners = {}
    for path in sources - STANDALONE:
        owner = next((d.as_posix() for d in PurePosixPath(path).parents
                      if d.as_posix() in roots), None)
        require(owner, f"source outside the project inventory: {path}")
        owners[path] = owner

    projects, excluded = [], set()
    for directory in sorted(roots):
        folder = root / directory
        manifest = tomllib.loads((folder / "agni.toml").read_text("utf-8"))
        pkg = manifest["package"]
        entry = directory + "/" + pkg["entry"]
        require(owners.get(entry) == directory, f"missing tracked entry: {entry}")
        path = folder / "agni-lint.toml"
        require(path.stat().st_size <= 65536, f"oversized policy: {path}")
        policy = tomllib.loads(path.read_text("utf-8"))
        wanted = {"profile": "first-party"}
        if directory in generated:
            names = generated[directory]
            require(isinstance(names, list) and names and names == sorted(set(names)),
                    f"{directory}: expected sorted distinct generated paths")
            wanted["generated"] = names
            for name in names:
                item = directory + "/" + name
                require(owners.get(item) == directory, f"missing or misowned generated file: {item}")
                with (root / item).open("rb") as stream:
                    require(b"Generated by " in stream.readline(512), f"missing generator header: {item}")
                excluded.add(item)
        require(policy == wanted, f"{path}: expected {wanted}")
        fmt_path = folder / "agni-fmt.toml"
        require(fmt_path.stat().st_size <= 65536, f"oversized formatter config: {fmt_path}")
        fmt_policy = tomllib.loads(fmt_path.read_text("utf-8"))
        require(fmt_policy == {"profile": "first-party"},
                f"{fmt_path}: expected {{'profile': 'first-party'}}")
        tests = sorted(p[len(directory) + 1:] for p in owners
                       if p.startswith(directory + "/tests/") and p.count("/") == directory.count("/") + 2)
        count = expected[directory]
        require(type(count) is int and count == len(tests),
                f"{directory}: expected {count} direct test programs, found {len(tests)}")
        target = targets.get(directory, "host")
        require(target in ("host", "windows-x64"), f"{directory}: invalid target {target}")
        project = Project(directory, pkg["name"], tests, target, "veyl" in manifest,
                          generated.get(directory, []))
        projects.append(project)
        print(f"PLAN {directory} first-party target={target} tests={count} veyl_sdk={project.sdk}")
    formatted = sorted(owners.keys() - excluded)
    total = sum(len(p.tests) for p in projects)
    require(formatted and total, "empty formatter or test program scope")
    for path in sorted(excluded):
        print(f"GENERATED {path} (formatter only, lint stays enabled)")
    print(f"INVENTORY projects={len(projects)} programs={total} sources={len(owners)} "
          f"formatter={len(formatted)} generated={len(excluded)}")
    return projects, formatted


def checked_json(agni: str, cwd: Path, *args: str) -> dict:
    result = subprocess.run([agni, *args], cwd=cwd, capture_output=True)
    if result.returncode:
        print(result.stderr.decode("utf-8", "replace"), file=sys.stderr)
        print(result.stdout.decode("utf-8", "replace"), file=sys.stderr)
        raise ValueError(f"{cwd}: agni {args[0]} exited {result.returncode}")
    data = json.loads(result.stdout)
    require(isinstance(data, dict), f"{cwd}: expected an Agni JSON report")
    return data


def inspect_policy(report: dict, folder: Path, source: str):
    expected_fmt = folder / "agni-fmt.toml"
    require(report["profile"] == "first-party" and report["build_checks"] is True
            and report["formatter"] is not None and Path(report["formatter"]) == expected_fmt,
            "effective policy or formatter differs")
    require(Path(report["member"]) == folder and Path(report["root"]) == folder
            and Path(report["file"]) == folder / source
            and report["generated"] is (source != "agni.toml"), f"wrong policy scope for {source}")
    rules = report["rules"]
    exact("first-party rules", set(FIRST_PARTY), set(rules))
    for name, level in FIRST_PARTY.items():
        rule = rules[name]
        require(rule["level"] == level and rule["origin"] and rule["locked"] is False,
                f"unexpected effective rule: {name}")


def success(report: dict, command: str):
    require(report["command"] == command and report["status"] == "success"
            and report["exit_code"] == 0, f"unsuccessful {command} report")


def check_format(agni: str, root: Path, sources: list[str], roots: set[str]):
    with tempfile.TemporaryDirectory() as tmp:
        response = Path(tmp) / "sources.txt"
        response.write_text("\n".join(sources) + "\n", encoding="utf-8", newline="\n")
        report = checked_json(agni, root, "fmt", "--check", "--format", "json", "@" + str(response))
    success(report, "fmt")
    require(sources and report["check"] is True and len(report["files"]) == len(sources),
            "incomplete formatter report")
    seen = set()
    for row in report["files"]:
        path = Path(row["path"]).relative_to(root).as_posix()
        owner = next((d.as_posix() for d in PurePosixPath(path).parents
                      if d.as_posix() in roots), None)
        expected_cfg = root / owner / "agni-fmt.toml" if owner else None
        require(expected_cfg is not None and row["config"] is not None
                and Path(row["config"]) == expected_cfg
                and row["changed"] is False and row["written"] is False,
                f"{path}: formatter settings or content differ")
        seen.add(path)
    exact("formatted files", set(sources), seen)


def require_clean_diagnostics(nested):
    diagnostics = nested.get("diagnostics")
    require(isinstance(diagnostics, list), "missing or invalid compiler diagnostics")
    if diagnostics:
        details = []
        for diagnostic in diagnostics:
            span = diagnostic["primary_span"]
            details.append(
                f"{span['file']}:{span['start_line']}:{span['start_column']}: "
                f"{diagnostic['severity']} {diagnostic['code']}: {diagnostic['message']}")
        raise ValueError("\n".join(details))


def default_jobs() -> int:
    return min(4, os.cpu_count() or 1)


def positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be >= 1")
    return parsed


def check_lint(agni: str, root: Path, project: Project) -> str:
    folder = root / project.directory
    options = ["--locked"]
    if project.target != "host":
        options.extend(["--target", project.target])
    report = checked_json(agni, folder, "lint", "--test", "--offline", "--no-daemon",
                          "-j", "1", "--format", "json", *options)
    success(report, "lint")
    target = report["target_model"]["name"]
    require(target and project.target in ("host", target) and report["locked"] is True
            and report["offline"] is True, "wrong target or lock mode")
    require([p["name"] for p in report["packages"] if p["path"] == "."] == [project.name],
            "wrong package in lint report")
    if project.sdk:
        require(any(p["name"] == "veyl" for p in report["phases"]), "missing Veyl SDK phase")
    tests = report["tests"]
    require(sorted(t["path"] for t in tests) == project.tests, "incomplete lint test program list")
    for row in [report, *tests]:
        truncated = "compiler_output_truncated" if row is report else "output_truncated"
        require(row[truncated] is False and row["exit_code"] == 0, "failed or truncated check")
        nested = json.loads(row["compiler_report_json"])
        require(nested["status"] == "success" and nested["target"] == target
                and nested["command"] == "check", "incomplete compiler report")
        require_clean_diagnostics(nested)
    return " ".join([f"LINT {project.directory} target={target} tests={len(tests)} diagnostics=0",
                     *project.tests])


def check_lockless(agni: str, root: Path, project: Project, files: set[str]) -> str:
    # The notes example depends on its parent via "../..". An unlocked lint
    # cannot prepare dependencies, and fetch must not leave a lock in the tree.
    require(project.directory + "/agni.lock" not in files, "unexpected tracked example lock")
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp).resolve()
        for path in files:
            if path.startswith("packages/"):
                target = copy / path
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(root / path, target)
        folder = copy / project.directory
        result = checked_json(agni, folder, "fetch", "--offline", "--format", "json")
        success(result, "fetch")
        require(result["offline"] is True and (folder / "agni.lock").is_file(),
                "offline example resolution did not produce a lock")
        return check_lint(agni, copy, project)


def check_project_policy(agni: str, root: Path, project: Project):
    folder = root / project.directory
    inspect_policy(checked_json(agni, folder, "lint", "--policy", "--json"),
                   folder, "agni.toml")
    for source in project.generated:
        inspect_policy(checked_json(agni, folder, "lint", "--policy", source, "--json"),
                       folder, source)


def run_project_lint(agni: str, root: Path, project: Project, files: set[str]) -> str:
    if project.directory in LOCKLESS_PROJECTS:
        return check_lockless(agni, root, project, files)
    return check_lint(agni, root, project)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--inventory", action="store_true", help="static scope and policy validation only")
    mode.add_argument("--agni", type=Path, help="run the complete gate with this Agni executable")
    parser.add_argument("--working-tree", action="store_true", help="also accept pending policy files locally")
    parser.add_argument("--jobs", type=positive_int, default=default_jobs(),
                        help="parallel project workers for policy and lint checks (default: %(default)s)")
    args = parser.parse_args(argv)
    step = "inventory"
    try:
        pending = git_files("--others", "--exclude-standard", "--", "*/agni-lint.toml",
                            "*/agni-fmt.toml", "packages/*/agni.toml")
        files = git_files()
        projects, sources = inventory(ROOT, files, pending, args.working_tree)
        if args.inventory:
            print("STATIC ONLY (formatter and lint not run)")
            return 0
        agni = str(args.agni.resolve(strict=True))
        workers = min(args.jobs, len(projects))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            policy_futures = [(project, pool.submit(check_project_policy, agni, ROOT, project))
                              for project in projects]
            try:
                for project, future in policy_futures:
                    step = project.directory + " policy"
                    future.result()
            except BaseException:
                for _, future in policy_futures:
                    future.cancel()
                raise
        step = "format"
        check_format(agni, ROOT, sources, {p.directory for p in projects})
        all_files = files | pending
        with ThreadPoolExecutor(max_workers=workers) as pool:
            lint_futures = [(project, pool.submit(run_project_lint, agni, ROOT, project, all_files))
                            for project in projects]
            try:
                for project, future in lint_futures:
                    step = project.directory + " lint"
                    print(future.result(), flush=True)
            except BaseException:
                for _, future in lint_futures:
                    future.cancel()
                raise
        print(f"COMPLETE formatted={len(sources)} linted={len(projects)} "
              f"programs={sum(len(p.tests) for p in projects)}")
        return 0
    except (KeyError, TypeError, ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(f"ERROR {step}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
