"""Check the exact R09/R10 fixture. Input is the two instrumented Null transcripts."""
from collections import defaultdict
import hashlib

OLD = bytes((i * 19 + 17) % 251 for i in range(1200))
NEW = bytes((i * 11 + 91) % 251 for i in range(1200))
TALL = bytes((i * 13 + 23) % 251 for i in range(8196))
# Each copy has x, y, width, height, bytes per pixel and expected tight bytes.
CASES = {
    "image": [(0, 0, 65, 2, 4, OLD[:520])],
    "replacement": [(0, 0, 64, 2, 4, OLD[:512])],
    "exact": [(0, 0, 1, 2048, 4, TALL[:8192])],
    "oversized": [(0, 0, 1, 2049, 4, TALL)],
    "page": [(0, 0, 300, 3, 1, OLD[:900])],
    "regions": [(1, 0, 1, 1, 1, NEW[1:2]), (0, 0, 257, 1, 1, NEW[:257]),
                (288, 2, 2, 1, 1, NEW[888:890])],
    "empty": [], "rejected": [],
    "multirow": [(0, 0, 257, 2, 1, NEW[:257] + NEW[300:557]),
                 (1, 1, 257, 2, 1, NEW[301:558] + NEW[601:858])],
    "resized": [(0, 0, 17, 3, 1, NEW[:51])],
    "tall_page": [(0, 0, 1, 2048, 1, TALL[:2048])],
    "oversized_regions": [(0, 0, 1, 1025, 1, TALL[:1025]),
                          (0, 1023, 1, 1025, 1, TALL[1023:2048])],
}
GROUPS = {"regions", "multirow", "oversized_regions"}
COPY = "cmd_copy_buffer_to_texture"
SOURCE_EVENTS = {"create_buffer", "memory", "write_buffer", "destroy_buffer", "flush_buffer"}


def select(events, op):
    return [e[1:] for e in events if e[0] == op]


def align(n, quantum):
    return (n + quantum - 1) // quantum * quantum


def verify_copies(events, expected, name):
    payloads = []
    for event in events:
        if event[0] == "payload":
            payloads.append(bytearray())
        if event[0] == "byte":
            payloads[-1].append(int(event[1]))
    copies = select(events, COPY)
    assert len(copies) == len(expected) == len(payloads), name
    assert all(b[:2] == copies[0][2:4] and b[4:] == ["0"] * 4 for b in select(events, "transition")), name
    offset = 0
    spans = []
    for i, (x, y, w, h, bpp, data) in enumerate(expected):
        c = copies[i]
        assert c[:4] == copies[0][:4], name
        pitch = align(w * bpp, 256)
        offset = align(offset, 512)
        assert list(map(int, c[4:])) == [0, 0, x, y, 0, w, h, 1, pitch, pitch * h, offset], (name, c)
        assert payloads[i] == data, (name, i, "logical texture bytes")
        spans.append([pitch, offset])
        offset += pitch * h
    return copies[0][:2], offset, spans


def verify(log, baseline):
    cases = defaultdict(list)
    name = "setup"
    for line in log.splitlines():
        if not line.startswith("RHIFT|"):
            continue
        event = line[6:].split()
        if event[0] == "case":
            name = event[1]
            assert name not in cases, name
        else:
            cases[name].append(event)
    assert list(cases) == ["setup", *CASES, "teardown"], list(cases)
    entire = [e for events in cases.values() for e in events]
    for op in ("cmd_abandon", "cmd_fault", "queue_submit_batch"):
        assert not select(entire, op), op
    assert len(select(entire, "queue_submit")) == 11  # Includes the renderer's default white texture.
    ring, = select(entire, "map_buffer")
    creates = select(entire, "create_buffer")
    assert creates[0] == ["524288", "39"]
    assert len(creates) == len(select(entire, "destroy_buffer"))
    for resource in ("texture", "texture_view"):
        assert len(select(entire, "create_" + resource)) == len(select(entire, "destroy_" + resource)) == 8
    serial, updates = 1, 0
    rows = {}
    for name, expected in CASES.items():
        ev = cases[name]
        count = len(expected)
        serial += int(count > 0)
        if name in GROUPS:
            updates += count
        assert select(ev, "receipt") == [["0", str(serial), str(serial), str(updates)]], name
        if not count:
            assert len(ev) == 1, name
            rows[name] = [serial, 0, [], 0, 0, 0]
            continue
        assert len(select(ev, "cmd_begin")) == 1 and select(ev, "queue_submit") == [["0"]], name
        assert ev[-2] == ["queue_submit", "0"], name
        assert [e[0] for e in ev if e[0] in ("transition", COPY)] == ["transition", COPY] * count + ["transition"], name
        assert select(ev, "cmd_barriers") == [["1", "0"]] * (count + 1), name
        first = "shader_read" if name in GROUPS else "undefined"
        states = [[first, "copy_dst"]] + [["copy_dst", "copy_dst"]] * (count - 1)
        assert [t[2:4] for t in select(ev, "transition")] == states + [["copy_dst", "shader_read"]], name
        source, end, spans = verify_copies(ev, expected, name)
        if baseline or end > 524288:
            # The old atlas staging allocator also rounded the last row group to 512.
            size = align(end, 512) if baseline and name in GROUPS else end
            assert select(ev, "create_buffer") == [[str(size), "32"]], name
            assert select(ev, "memory") == [["upload"]], name
            assert select(ev, "write_buffer") == [source + ["0", str(size)]], name
            assert source != ring and not select(ev, "flush_buffer"), name
        else:
            size = 0
            assert source == ring and not select(ev, "create_buffer") and not select(ev, "write_buffer"), name
            assert select(ev, "flush_buffer") == [ring + ["0", str(end)]], name
            assert ev[-3][0] == "flush_buffer", name
        rows[name] = [serial, count + 1, spans, sum(len(c[-1]) for c in expected), end, size]

    # Only the validated staging source changes. Retain destination identities,
    # offsets, pitches, every consumed byte, transitions, lifetimes and receipts.
    normal = []
    for name, events in cases.items():
        normal.append("case " + name)
        for e in events:
            if e[0] in SOURCE_EVENTS:
                continue
            if e[0] == COPY:
                e = [COPY, "SOURCE"] + e[3:]
            normal.append(" ".join(e))
    return "\n".join(normal) + "\n", rows


def compare(base, candidate):
    if not __debug__:
        raise RuntimeError("This proof requires Python assertions")
    before, old = verify(base, True)
    after, new = verify(candidate, False)
    if before != after:
        raise ValueError("Different normalized Null traces")
    return {
        "sha256": hashlib.sha256(before.encode()).hexdigest(),
        "columns": ["receipt", "barriers", "pitch_offset_pairs", "logical_bytes",
                    "occupied_end", "base_staging_bytes", "candidate_staging_bytes"],
        "cases": {k: old[k] + [new[k][-1]] for k in old},
    }
