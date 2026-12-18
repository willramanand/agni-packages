# Rhift CPU recording comparisons

Start in `packages/rhift`. Use fresh output directories outside the source tree.
The first command needs Python only. The second builds one Release executable
and runs both sides in separate validation processes with small functional
counts. It records zero for every elapsed field. Keep the resulting directory
for the quiet window.

```sh
python -IB tests/test_bench_api.py
python -I tools/bench_api.py --smoke --agni /path/to/agni --out /scratch/rhift-check
```

When the system is idle, stop other builds and tracing. Record the actual
power source and power profile in place of the example. Leave the source,
host, CPU policy, Python, and prepared executable unchanged.

```sh
python -I tools/bench_api.py --measure /scratch/rhift-check --out /scratch/rhift-study --quiet-confirmed --power-state "AC, balanced" --pairs 10
```

The driver is for Windows and Linux. Each pair needs two 750 ms aggregate CPU
samples before admission, plus a check across the pair and one after.
Any sample over 10% aborts the study. Use a fresh directory on retry and
retain partial observations. An idle machine with few cores may exceed this
conservative gate while running the benchmark itself.

## What is timed

These are warmed, monotonic elapsed CPU recording intervals for manual and
convenience calls at the **same revision**, on the first Null adapter. One
executable keeps the compiler, runtime checks, source revision, and assets
fixed. Each process runs the complete suite once to warm it and once to report.
The fixed order and operation counts are identical on both sides. Creation,
logging, submission, waiting and verification are outside the clocks.
Validation runs separately. Timings use debug off, one queue and one frame
slot. Null has no native driver, presentation mode or GPU timestamps.

| Case | One operation | Observable result |
| --- | --- | --- |
| triangle | Complete 40-byte push by raw byte view or typed value, then one draw in an active 64×64 pass | Submitted draw count |
| compute | Begin pass, bind pipeline and group, push 8 bytes, dispatch 4×1×1, end pass and order the next read/write | Submitted dispatch and barrier counts |
| descriptors | Construct both lit and depth descriptors by literal or generated call, expose both to the optimizer barrier | Sum of the two push spans |
| upload | Record a 64×2 RGBA8 update with two barriers and one copy, using a known tight manual layout or the checked region API | 512 bytes per update, no gaps, one contiguous ring flush on submission |
| retire | Pop a buffer owner and retire directly or with a borrowed receipt helper, in groups of 128 | All 128 buffers remain live until delayed completion |
| collect | Reclaim one buffer on average in a collection of 128 completed buffers | Pending count and live buffers return to zero |

The checker poisons the mapped ring, reads back all 4,096 source bytes and
compares them against the expected pattern. Null counts texture copies and
discards pushed bytes. Run `tests/tutorial_parity.py` separately for exact
tutorial payloads and command order. Run `shaders/programs` tests for full
descriptor parity. The binary's checksums are counters and descriptor spans,
not image checks. The retirement clock includes the same list pop on both
sides. The upload comparison intentionally includes the checked footprint
calculation on the convenience path. The manual path has a known footprint.

## Reading results

- `validated.json` records the compiler and executable hashes, inputs, build
  command and host. `study.json` records the command, stated power profile and
  policy. Raw stdout, return code, CPU observations and parsed rows are saved.
- First compare manual against itself in ten pairs. Freeze each margin before
  running the comparison using the nearest-rank p95 absolute paired percent
  change, capped at 5%. Noise over the cap, zero margin, directional drift
  or a batch under 500 µs prevents an equivalence conclusion.
- Then alternate manual/convenience and convenience/manual for ten pairs.
  `report.json` includes median and nearest-rank p95 ns per operation,
  individual percentage changes and central distribution-free paired median
  intervals. Each interval is [lower, upper, coverage]. For ten independent
  pairs the second and ninth ordered deltas cover at least 97.85%.
  These are per-workload intervals without a simultaneous coverage guarantee.
- The entire median percentage interval must fit within the frozen margin
  and the p95 increase must stay within that margin. A positive lower bound
  or at least 80% slower pairs calls for investigation even within noise.
  Exit 2 flags an inconclusive or slower comparison. Incomplete observations
  produce no final report. If precision is insufficient, repeat with an even
  larger pair count on the same preparation. Its initial margins are ceilings.
  Retain and disclose every study.
- Conclusions apply only to the recorded Null batches. Cold caches, native
  pipeline creation, compilation, allocations, peak memory, upload stress
  with padding or overflow, full frame latency and GPU cost need independent
  measurements.
