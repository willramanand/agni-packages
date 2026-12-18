#!/usr/bin/env python3
"""Compare manual and convenience Rhift recording on Null. See api_bench/README.md."""
import argparse
import ctypes
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import shutil
import statistics
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "tools/api_bench"
EXE = "rhift_api_bench" + (".exe" if os.name == "nt" else "")
# Functional operations, measured operations, expected checksum per operation.
CASES = {
    "triangle": (64, 2000000, 1), "compute": (64, 100000, 1),
    "descriptors": (64, 150000, 128), "upload": (8, 16384, 512),
    "retire": (256, 32768, 1), "collect": (256, 32768, 1),
}
MAX_MARGIN = 5.0
MAX_BUSY = 10.0
MIN_BATCH_NS = 500000


def write(path, value):
    with path.open("x", encoding="utf-8") as file:
        json.dump(value, file, indent=2, allow_nan=False)
        file.write("\n")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sources():
    result = {"rhift/tools/bench_api.py": digest(Path(__file__))}
    for base in (ROOT, ROOT.parent / "jobs", ROOT / "bindings/d3d12", ROOT / "bindings/vulkan",
                 ROOT / "shaders", ROOT / "shaders/programs", SUITE):
        for path in (base / "agni.toml", base / "agni.lock", *(base / "src").rglob("*")):
            if path.is_file():
                result[path.relative_to(ROOT.parent).as_posix()] = digest(path)
    for path in (ROOT / "shaders/out").rglob("*"):
        if path.is_file():
            result[path.relative_to(ROOT.parent).as_posix()] = digest(path)
    return result


def parse(text, side, mode):
    lines = text.splitlines()
    if len(lines) != len(CASES) + 1 or lines[-1] != f"PASS {side} {mode}":
        raise ValueError(f"incomplete output for {side} {mode}")
    result = {}
    for line, (name, (small, large, factor)) in zip(lines[:-1], CASES.items()):
        tag, case, size, elapsed, check = line.split()
        ops, ns, checksum = int(size), int(elapsed), int(check)
        if (tag != "RHIFT" or case != name or ops != (small if mode == "check" else large)
                or checksum != ops * factor or (ns != 0 if mode == "check" else ns <= 0)):
            raise ValueError(line)
        result[name] = {"ops": ops, "ns": ns, "checksum": checksum}
    return result


def execute(exe, side, mode, path):
    cmd = [str(exe), side, mode]
    start = time.time_ns()
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    write(path, dict(argv=cmd, start_unix_ns=start, returncode=p.returncode, stdout=p.stdout, stderr=p.stderr))
    if p.returncode or p.stderr:
        raise RuntimeError(f"{side} {mode} failed, see {path}")
    return parse(p.stdout, side, mode)


def host():
    return dict(os=platform.platform(), cpu=platform.processor() or platform.machine(),
                machine=platform.node(), logical_cpus=os.cpu_count(), python=sys.version)


def prepare(out, agni):
    cmd = [agni, "build", "--release", "--locked", "--offline", "-j", "1", "--manifest-path", "agni.toml"]
    files = sources()
    with (out / "build.log").open("xb") as log:
        subprocess.run(cmd, cwd=SUITE, stdout=log, stderr=subprocess.STDOUT, check=True)
    exe = out / EXE
    shutil.copy2(SUITE / ".agni/build/release" / EXE, exe)
    for side in ("manual", "typed"):
        execute(exe, side, "check", out / f"check-{side}.json")
    if files != sources():
        raise RuntimeError("source changed during build")
    revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
                              capture_output=True).stdout.strip()
    version = subprocess.check_output([agni, "--version"], text=True).strip()
    write(out / "validated.json", dict(host=host(), compiler=version, compiler_sha256=digest(Path(agni)),
          command=cmd, cwd=str(SUITE), git_head=revision, files=files, executable_sha256=digest(exe),
          executable_size=exe.stat().st_size, debug="validation", argv=sys.argv))
    print("Release functional checks passed, no timing observations saved.")


def cpu_ticks():
    if os.name == "nt":
        idle, kernel, user = (ctypes.c_ulonglong() for _ in range(3))
        if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
            raise OSError("GetSystemTimes")
        return idle.value, kernel.value + user.value
    fields = Path("/proc/stat").read_text().splitlines()[0].split()
    if fields[0] != "cpu":
        raise RuntimeError("no aggregate CPU observer")
    counters = list(map(int, fields[1:9]))
    return counters[3], sum(counters)


def busy():
    a, b = cpu_ticks()
    time.sleep(0.75)
    c, d = cpu_ticks()
    if d <= b or not 0 <= c - a <= d - b:
        raise RuntimeError("invalid CPU observation")
    return 100 * (1 - (c - a) / (d - b))


def pairs(out, exe, count, control):
    rows = []
    for i in range(count):
        prefix = ("noise" if control else "compare") + f"-{i:03}"
        values = {}
        before = [busy(), busy()]
        write(out / f"{prefix}-host.json", before)
        if max(before) > MAX_BUSY:
            raise RuntimeError(f"busy host before {prefix}, retain partial observations and rerun separately")
        order = "AB" if i % 2 == 0 else "BA"
        start_idle, start_total = cpu_ticks()
        for label in order:
            side = "manual" if control or label == "A" else "typed"
            values[label] = execute(exe, side, "warm", out / f"{prefix}-{label}.json")
        end_idle, end_total = cpu_ticks()
        if end_total <= start_total or not 0 <= end_idle - start_idle <= end_total - start_total:
            raise RuntimeError("invalid CPU observation")
        during = 100 * (1 - (end_idle - start_idle) / (end_total - start_total))
        after = busy()
        row = dict(index=i, order=order, host_before=before, host_during=during, host_after=after, **values)
        write(out / f"{prefix}.json", row)
        if max(after, during) > MAX_BUSY:
            raise RuntimeError(f"busy host after {prefix}, refuse comparison")
        rows.append(row)
    return rows


def p95(values):
    return sorted(values)[math.ceil(len(values) * .95) - 1]


def interval(values):
    # Exact central nonparametric interval for the population paired median.
    xs = sorted(values)
    n = len(xs)
    if n < 10:
        raise ValueError("insufficient pairs")
    tail = 0
    for i in range(n // 2):
        following = tail + math.comb(n, i)
        if 40 * following > (1 << n):
            break
        tail = following
    return [xs[i - 1], xs[-i], 1 - (2 * tail) / (1 << n)]


def distribution(values):
    return {"median": statistics.median(values), "p95": p95(values)}


def summary(rows, case):
    a, b = ([row[label][case]["ns"] / row[label][case]["ops"] for row in rows] for label in "AB")
    # Both sides have the same checked operation count. Compute ratios on integer batch times.
    lhs, rhs = ([row[label][case]["ns"] for row in rows] for label in "AB")
    pct = [100 * (y - x) / x for x, y in zip(lhs, rhs)]
    delta = [y - x for x, y in zip(a, b)]
    return dict(a_ns_per_op=distribution(a), b_ns_per_op=distribution(b),
                median_delta_ns=statistics.median(delta), median_pct=statistics.median(pct),
                paired_pct=pct, median_ci_pct=interval(pct), median_ci_ns=interval(delta),
                slower=sum(x > 0 for x in pct),
                min_batch_ns=min(row[label][case]["ns"] for row in rows for label in "AB"),
                p95_change_pct=100 * (p95(rhs) - p95(lhs)) / p95(lhs))


def noise_report(rows):
    report = {}
    for case in CASES:
        stats = summary(rows, case)
        noise = p95([abs(x) for x in stats["paired_pct"]])
        report[case] = dict(stats, abs_noise_pct=noise, margin_pct=min(noise, MAX_MARGIN))
    return report


def verdict(stats, noise, margin):
    low, high, _ = stats["median_ci_pct"]
    if low > 0 or stats["slower"] * 5 >= len(stats["paired_pct"]) * 4:
        return "investigate-slower"
    if min(stats["min_batch_ns"], noise["min_batch_ns"]) < MIN_BATCH_NS:
        return "unverified-short"
    if noise["abs_noise_pct"] > MAX_MARGIN or margin <= 0 or noise["median_ci_pct"][0] > 0 or noise["median_ci_pct"][1] < 0:
        return "unverified-noise"
    if stats["p95_change_pct"] > margin:
        return "unverified-tail"
    if -margin <= low and high <= margin:
        return "within-repeatability"
    return "unverified-interval"


def compare(out, prepared, count, power):
    checked = load(prepared / "validated.json")
    exe = prepared / EXE
    if checked["host"] != host() or checked["files"] != sources() or digest(exe) != checked["executable_sha256"]:
        raise ValueError("source, binary or host changed since validation")
    for side in ("manual", "typed"):
        execute(exe, side, "check", out / f"check-{side}.json")
    write(out / "study.json", dict(argv=sys.argv, build=checked, power=power, pairs=count,
          backend="Null", validation="separate", debug="off", cache="one untimed warmup suite per process",
          max_busy_pct=MAX_BUSY, max_margin_pct=MAX_MARGIN, min_batch_ns=MIN_BATCH_NS,
          metric="monotonic wall ns during CPU recording", executable=str(exe)))
    noise = noise_report(pairs(out, exe, count, True))
    write(out / "noise.json", noise)
    # Repeats with this preparation cannot enlarge a prior margin.
    frozen = prepared / "margins.json"
    if not frozen.exists():
        write(frozen, {case: n["margin_pct"] for case, n in noise.items()})
    limits = load(frozen)
    margins = {case: min(limits[case], n["margin_pct"]) for case, n in noise.items()}
    write(out / "margins.json", margins)
    rows = pairs(out, exe, count, False)
    if digest(exe) != checked["executable_sha256"] or checked["files"] != sources():
        raise ValueError("source or binary changed during study")
    report = {}
    for case, margin in margins.items():
        stats = summary(rows, case)
        decision = verdict(stats, noise[case], margin)
        report[case] = dict(stats, margin_pct=margin, status=decision)
        print(f"{case}: {stats['median_pct']:+.2f}%   {decision}")
    write(out / "report.json", report)
    return 0 if all(c["status"] == "within-repeatability" for c in report.values()) else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--smoke", action="store_true")
    mode.add_argument("--measure", type=Path, metavar="PREPARED")
    parser.add_argument("--agni", default=os.environ.get("AGNI_BIN") or os.environ.get("AGNI") or "agni")
    parser.add_argument("--pairs", type=int, default=10)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--power-state")
    parser.add_argument("--quiet-confirmed", action="store_true")
    opts = parser.parse_args()
    if opts.pairs < 10 or opts.pairs % 2:
        parser.error("use at least ten pairs, even to balance ordering")
    if opts.measure and (not opts.quiet_confirmed or not (opts.power_state or "").strip()):
        parser.error("measurement requires --quiet-confirmed and --power-state")
    out = opts.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    if opts.smoke:
        agni = shutil.which(opts.agni)
        if not agni:
            parser.error("set --agni")
        prepare(out, str(Path(agni).resolve()))
        return 0
    return compare(out, opts.measure.resolve(), opts.pairs, opts.power_state)


if __name__ == "__main__":
    raise SystemExit(main())
