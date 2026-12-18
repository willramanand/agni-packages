"""Build matched SQL and StringView probes, then check or measure interleaved cases."""
import argparse
import ctypes
import hashlib
import json
import os
import random
import re
import shutil
import statistics
import subprocess
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXE = ".exe" if os.name == "nt" else ""
CASES = {
    "empty": 20_000_000, "pack": 20_000_000, "prebuilt": 20_000_000, "borrow": 5_000_000,
    "sqlite_empty": 50_000, "sqlite_args": 50_000, "stmt_empty": 50_000, "stmt_args": 50_000,
    "pg": 150, "async_pg": 150, "async_empty": 120_000, "async_args": 120_000,
    "async_stmt_empty": 120_000, "async_stmt_args": 120_000, "flag": 500_000,
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_spec(compiler, packages, suite):
    names = ["sql-sqlite", "sql-wire"] if suite == "sql" else ["cord"]
    source = HERE / ("main.agni" if suite == "sql" else "text.agni")
    lines = ["schema_version=2", 'entry_package="app"', "[[packages]]", 'id="app"',
             f"root={json.dumps(HERE.as_posix())}", 'source_root="."', f'entry="{source.name}"',
             "[packages.dependencies]"]
    inputs = {str(p): sha(p) for p in [source, compiler]}
    for name in names:
        alias = name.replace("-", "_")
        lines.append(f'{alias}="{alias}"')
    for name in names:
        root = packages / name
        if not (root / "src/lib.agni").is_file():
            raise ValueError(f"Missing package entry: {root / 'src/lib.agni'}")
        for p in sorted((root / "src").rglob("*.agni")):
            inputs[str(p)] = sha(p)
        lines.extend(["[[packages]]", f'id="{name.replace("-", "_")}"',
                      f"root={json.dumps(root.as_posix())}", 'source_root="src"', 'entry="src/lib.agni"'])
    return source, "\n".join(lines) + "\n", inputs


def build(compiler, packages, out, suite):
    source, contents, inputs = build_spec(compiler, packages, suite)
    out.mkdir(parents=True, exist_ok=False)
    plan = out / "plan.toml"
    plan.write_text(contents, encoding="utf8")
    exe = out / ("probe" + EXE)
    cmd = [str(compiler), "build", str(source), "--source-plan", str(plan), "--no-daemon",
           "--release", "--verbose", "--cache-root", str(out / "cache"), "-o", str(exe)]
    with (out / "build.log").open("w") as f:
        status = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT).returncode
    manifest = dict(command=cmd, inputs=inputs, status=status, plan_sha256=sha(plan))
    if not status:
        manifest.update(exe_sha256=sha(exe), exe_bytes=exe.stat().st_size)
    (out / "build.json").write_text(json.dumps(manifest, indent=2))
    print(out, "build", status, flush=True)
    return status


def verified_exe(path, packages, suite, compiler=None):
    manifest = json.loads((path / "build.json").read_text())
    if manifest["status"] != 0:
        raise ValueError(f"Build failed: {path}")
    compiler = compiler.resolve() if compiler else Path(manifest["command"][0])
    _, expected_plan, current = build_spec(compiler, packages, suite)
    plan = path / "plan.toml"
    if sha(plan) != manifest["plan_sha256"] or plan.read_text(encoding="utf8") != expected_plan:
        raise ValueError(f"Source plan does not match {suite} at {packages}: {plan}")
    recorded = manifest["inputs"]
    for name in sorted(recorded.keys() | current.keys()):
        if recorded.get(name) != current.get(name):
            raise ValueError(f"Build input changed: {name}. Rebuild in a fresh work directory.")
    exe = path / ("probe" + EXE)
    if sha(exe) != manifest["exe_sha256"]:
        raise ValueError(f"Binary changed: {exe}")
    return exe


def peak_bytes(proc):
    if os.name != "nt":
        return None
    class Counters(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("faults", ctypes.c_ulong),
                    ("peak", ctypes.c_size_t), ("other", ctypes.c_size_t * 7)]
    counters = Counters()
    if ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(int(proc._handle)),
                                                ctypes.byref(counters), ctypes.sizeof(counters)):
        return counters.peak
    return None


def invoke(exe, case, n):
    with subprocess.Popen([exe, case, str(n)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as p:
        try:
            out, error = p.communicate(timeout=120)
        except subprocess.TimeoutExpired:
            p.kill()
            p.communicate()
            raise
        peak = peak_bytes(p)
    match = re.fullmatch(r"ok workload=(\w+) ops=(\d+) ns=(\d+)(?: pg_bytes=(\d+))?", out.strip())
    if p.returncode or not match or match[1] != case or int(match[2]) != n:
        raise RuntimeError(f"{exe} {case} exit={p.returncode} {out} {error}")
    ns = int(match[3])
    return dict(ops=n, ns=ns, ns_per_op=ns / n, peak_bytes=peak,
                pg_bytes=int(match[4]) if match[4] else None)


def run(args):
    variants = {}
    for item in args.variant:
        name, folder = item.split("=", 1)
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", name) or name in variants:
            raise ValueError("Give each variant a distinct simple name")
        variants[name] = Path(folder).resolve()
    if args.mode == "build":
        return int(any([build(args.agni.resolve(), pkgs, args.work / name, args.suite)
                        for name, pkgs in variants.items()]))
    cases = args.cases or (["flag"] if args.suite == "cord" else list(CASES)[:-1])
    smoke = args.mode == "check"
    rounds = 1 if smoke else args.samples + args.warmups
    if not smoke and (args.samples < 5 or args.warmups < 1):
        raise ValueError("Timed runs need a warmup and at least five observations")
    # Verify every label before opening the log or starting any child process.
    exes = {name: verified_exe(args.work / name, pkgs, args.suite, args.agni)
            for name, pkgs in variants.items()}
    rng = random.Random(20261216)
    results = defaultdict(list)
    log = args.work / (args.mode + ".jsonl")
    with log.open("x", encoding="utf8") as f:
        for i in range(rounds):
            rng.shuffle(cases)
            for case in cases:
                order = list(variants)
                if i % 2:
                    order.reverse()
                for name in order:
                    row = invoke(exes[name], case, 3 if smoke else CASES[case])
                    measured = not smoke and i >= args.warmups
                    row.update(variant=name, case=case, round=i, measured=measured)
                    print(json.dumps(row), file=f, flush=True)
                    if measured:
                        results[case, name].append(row["ns_per_op"])
            print(i + 1, "/", rounds, flush=True)
    for (case, name), obs in sorted(results.items()):
        print(case, name, "n", len(obs), "median ns/op", statistics.median(obs), "worst", max(obs))
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["build", "check", "time"])
    ap.add_argument("--variant", action="append", required=True, help="label=path/to/packages")
    ap.add_argument("--work", required=True, type=Path)
    ap.add_argument("--agni", help="Agni executable, required for build")
    ap.add_argument("--suite", choices=["sql", "cord"], default="sql")
    ap.add_argument("--cases", nargs="+", choices=CASES)
    ap.add_argument("--warmups", type=int, default=2)
    ap.add_argument("--samples", type=int, default=10)
    options = ap.parse_args()
    options.work = options.work.resolve()
    if options.mode == "build" and options.agni is None:
        ap.error("--agni is required for build")
    if options.agni is not None:
        selected = shutil.which(options.agni)
        if not selected:
            ap.error(f"Agni executable not found: {options.agni!r}")
        options.agni = Path(selected).resolve()
    raise SystemExit(run(options))
