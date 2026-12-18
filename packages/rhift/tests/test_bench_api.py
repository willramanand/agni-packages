"""Synthetic controls only, no compiler or device required."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location("bench_api", Path(__file__).resolve().parents[1] / "tools/bench_api.py")
bench = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bench)


def output(side="manual", mode="warm", ns=10000000):
    lines = []
    for name, (small, large, factor) in bench.CASES.items():
        n = small if mode == "check" else large
        elapsed = 0 if mode == "check" else ns
        lines.append(f"RHIFT {name} {n} {elapsed} {n * factor}")
    return "\n".join(lines + [f"PASS {side} {mode}"])


def observations(changes):
    a = bench.parse(output(), "manual", "warm")
    return [dict(A=a, B=bench.parse(output(ns=10000000 + d * 100000), "manual", "warm")) for d in changes]


class Controls(unittest.TestCase):
    def test_shape(self):
        text = output()
        for bad in (text.replace("2000000", "5", 1), text.replace("10000000", "0", 1),
                    text.replace("PASS manual", "PASS typed"), text.replace("8388608", "0"),
                    text[:-10], text + "\nextra"):
            with self.assertRaises(ValueError):
                bench.parse(bad, "manual", "warm")
        self.assertEqual(bench.parse(output(mode="check"), "manual", "check")["upload"]["checksum"], 4096)

    def test_interval(self):
        with self.assertRaises(ValueError):
            bench.interval(range(9))
        self.assertEqual(bench.interval(range(1, 11)), [2, 9, 1 - 22 / 1024])
        self.assertEqual(bench.interval(range(1, 21))[:2], [6, 15])
        self.assertEqual(bench.p95(range(1, 21)), 19)

    def test_decisions(self):
        def decide(changes, noise):
            stats = bench.summary(observations(changes), "upload")
            ref = bench.noise_report(observations(noise))["upload"]
            return bench.verdict(stats, ref, ref["margin_pct"])

        quiet = [-2, 2] * 5
        self.assertEqual(decide([0] * 10, quiet), "within-repeatability")
        self.assertEqual(decide([1] * 10, quiet), "investigate-slower")
        self.assertEqual(decide([0] * 10, [-7, 7] * 5), "unverified-noise")
        self.assertEqual(decide([0] * 10, [1] * 10), "unverified-noise")
        self.assertEqual(decide([0] * 9 + [6], quiet), "unverified-tail")
        self.assertEqual(decide([-5, 1] * 5, quiet), "unverified-interval")

    def test_order_and_busy_host(self):
        for control in (True, False):
            with tempfile.TemporaryDirectory() as temp:
                out = Path(temp)
                with patch.object(bench, "busy", return_value=0), patch.object(
                    bench, "cpu_ticks", side_effect=[(0, 0), (95, 100)] * 2
                ), patch.object(bench, "execute", return_value={}) as execute:
                    rows = bench.pairs(out, "exe", 2, control)
                    self.assertEqual([r["order"] for r in rows], ["AB", "BA"])
                    self.assertEqual([c.args[1] for c in execute.call_args_list],
                                     ["manual"] * 4 if control else ["manual", "typed", "typed", "manual"])
        with tempfile.TemporaryDirectory() as temp, patch.object(bench, "busy", return_value=100), \
                patch.object(bench, "execute") as execute:
            with self.assertRaises(RuntimeError):
                bench.pairs(Path(temp), "exe", 1, True)
            execute.assert_not_called()

    def test_noise_frozen_before_candidate(self):
        files = {"key": "sha"}
        with tempfile.TemporaryDirectory() as temp, patch.object(bench, "execute"), \
                patch.object(bench, "sources", return_value=files):
            prepared = Path(temp)
            exe = prepared / bench.EXE
            exe.write_bytes(b"synthetic")
            bench.write(prepared / "validated.json", dict(host=bench.host(), files=files,
                                                         executable_sha256=bench.digest(exe)))
            for size in [1, 4]:
                out = prepared / str(size)
                out.mkdir()

                def fake_pairs(root, binary, count, control):
                    if control:
                        return observations([-size, size] * 5)
                    self.assertEqual(json.loads((out / "margins.json").read_text())["triangle"], 1)
                    return observations([0] * count)

                with patch.object(bench, "pairs", side_effect=fake_pairs), patch("builtins.print"):
                    self.assertEqual(bench.compare(out, prepared, 10, "fixture"), 0)
                self.assertTrue((out / "report.json").is_file())
            exe.write_bytes(b"different")
            with self.assertRaises(ValueError):
                bench.compare(prepared, prepared, 10, "fixture")


if __name__ == "__main__":
    unittest.main()
