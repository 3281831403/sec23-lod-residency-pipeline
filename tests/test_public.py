"""Public checks for sec23-lod-residency-pipeline.

The batch below is generated deterministically so a failure is reproducible.
Nothing here measures a budget; it pins the contract the counted targets are
built on: what a batch reports about itself, what a hit looks like, how the score
floor narrows a result, that the payload round-trips and that the summary carries
the documented fields.
"""

from __future__ import annotations

import json
import random
import re

from lres import cache, index, pipeline, query

KINDS = ('static', 'skinned', 'foliage', 'terrain')
FIELDS = (('w', 64, 7680, True), ('h', 64, 4320, True), ('tris', 100, 2000000, False), ('ms', 1, 2000, False))
FIELD_NAMES = tuple(name for name, _low, _high, _even in FIELDS)
LEVELS = index.LEVELS
LEVEL_BY_NAME = index.LEVEL_BY_NAME
KEY = "mesh"
LEVEL = "tier"
HIT_NUM = "ms"
KIND = "anim"
CLIPS = "meshes"
TOP = "top_anims"

FLOORS = (250, 400, 550, 700)
TIGHT_FLOORS = (0, 60, 120, 180, 240, 300, 360, 420, 480, 540)
LIMITS = (3, 5, 8, 12)

NAME_PATTERN = re.compile(r"[a-z][a-z0-9_-]{1,15}\Z")
NUMBER_PATTERN = re.compile(r"-?[0-9]{1,7}\Z")

GEOMETRIES = (
    (1920, 1080), (1280, 720), (960, 540),
    (640, 360), (480, 270), (320, 180),
    (256, 144), (192, 108), (128, 72),
)
CAPS = (200, 1000, 15000, 40000, 120000, 480000, 1000000)
DURATIONS = (1, 2, 4, 8, 16, 32, 64, 128, 256)


def make_lines(seed, n):
    """Deterministic batch of well formed lod mesh lines."""
    rng = random.Random(seed)
    lines = []
    for position in range(n):
        width, height = rng.choice(GEOMETRIES)
        kind = rng.choice(KINDS)
        if rng.random() < 0.15:
            kind = kind.upper()
        lines.append(
            "m%04d|%s|%d|%d|%d|%d"
            % (
                position + 1,
                kind,
                width,
                height,
                rng.choice(CAPS),
                rng.choice(DURATIONS),
            )
        )
    return lines


def bad_lines():
    """lod mesh malformed lines, covering every rejection reason."""
    return ['not-a-m-line', 'm0099|static|1024|512|666733', 'm0099|static|1024|512|666733|667|extra', '', 'M0099|static|1024|512|666733|667', '0001|static|1024|512|666733|667', 'm|static|1024|512|666733|667', 'm0099|zz1|1024|512|666733|667', 'm0099||1024|512|666733|667', 'm0099|staticx|1024|512|666733|667', 'm0099|static|63|512|666733|667', 'm0099|static|1024|63|666733|667', 'm0099|static|0|512|666733|667', 'm0099|static|7681|512|666733|667', 'm0099|static|1024|4321|666733|667', 'm0099|static|abc|512|666733|667', 'm0099|static|1024|512|99|667', 'm0099|static|1024|512|2000001|667', 'm0099|static|1024|512|666733|0', 'm0099|static|1024|512|666733|1s']


BOUNDARY_LINES = ['mb01|static|64|64|100|1', 'mb02|skinned|7680|4320|2000000|2000', 'mb03|foliage|66|64|100|1', 'mb04|terrain|7678|4320|2000000|2000']

EDGE_LINES = ['mdup|static|512|256|1000050|1000', 'mdup|static|512|256|1000050|1000', 'mdup|skinned|512|256|1000050|1000', 'mbig|static|7680|4320|2000000|2000', 'msml|skinned|64|64|100|1', 'mbad1|static|63|256|1000050|1000', 'mbad2|skinned|512|4321|1000050|1000', 'mbad3|static|512|256|abc|1000']
EDGE_ACCEPTED = 5
EDGE_REJECTED = 3

def make_requests(seed, n, limit=None):
    """Deterministic batch of distinct requests."""
    rng = random.Random(seed)
    floors = FLOORS if limit is None else TIGHT_FLOORS
    specs = []
    seen = set()
    attempts = 0
    while len(specs) < n:
        attempts += 1
        if attempts > 40000:
            raise ValueError("cannot build %d distinct requests" % n)
        spec = {
            LEVEL: rng.choice([level["name"] for level in LEVELS]),
            "min_score": rng.choice(floors),
            "limit": limit if limit is not None else rng.choice(LIMITS),
        }
        key = (spec[LEVEL], spec["min_score"], spec["limit"])
        if key in seen:
            continue
        seen.add(key)
        specs.append(spec)
    return specs


def malformed_six():
    """Six malformed lines covering six different rejection reasons."""
    return bad_lines()[4:10]


def batch_with_rejects(seed, total, bad):
    """A batch of ``total`` lines that carries ``bad`` malformed lines."""
    good = make_lines(seed, total - bad)
    half = len(good) // 2
    noisy = bad_lines() * (bad // len(bad_lines()))
    return good[:half] + noisy + good[half:]


def parse_reference(lines):
    """Independent reading of a batch, used as ground truth."""
    records = []
    for line in lines:
        parts = line.strip().split("|")
        if len(parts) != 6:
            continue
        name, kind, t1, t2, t3, t4 = parts
        if not NAME_PATTERN.match(name):
            continue
        kind = kind.strip().lower()
        if kind not in KINDS:
            continue
        values = {}
        refused = False
        for text, (field, low, high, even) in zip((t1, t2, t3, t4), FIELDS):
            if not NUMBER_PATTERN.match(text):
                refused = True
                break
            value = int(text)
            if even and value % 2:
                refused = True
                break
            if not low <= value <= high:
                refused = True
                break
            values[field] = value
        if refused:
            continue
        record = {"id": len(records), KEY: name, KIND: kind}
        record.update(values)
        records.append(record)
    return records


def ref_score(record, level):
    """Ground truth score, worked out without asking the implementation."""
    area = record["w"] * record["h"]
    area_slack = (level["px"] - area) * 1000 // level["px"]
    layer_slack = (level["tris"] - record["tris"]) * 1000 // level["tris"]
    time_slack = (level["ms"] - record["ms"]) * 1000 // level["ms"]
    score = 1000 - (area_slack + layer_slack + time_slack) // 4
    if score < 0:
        return 0
    if score > 1000:
        return 1000
    return score


def ref_feeds(record, level):
    """Ground truth: can this record serve this level at all."""
    return record["w"] * record["h"] <= level["px"] and record["tris"] <= level["tris"] and record["ms"] <= level["ms"]


def reference_hits(records, spec):
    """What a request must return, as plain hit dicts."""
    level = LEVEL_BY_NAME[spec[LEVEL]]
    rows = []
    for record in records:
        if not ref_feeds(record, level):
            continue
        score = ref_score(record, level)
        if score < spec["min_score"]:
            continue
        rows.append((score, record))
    rows.sort(key=lambda pair: (-pair[0], pair[1][KEY]))
    return [
        {"id": record[KEY], LEVEL: level["name"], "score": score, HIT_NUM: record[HIT_NUM]}
        for score, record in rows[: spec["limit"]]
    ]


def expected_indexed(records):
    total = 0
    for record in records:
        for level in LEVELS:
            if ref_feeds(record, level):
                total += 1
    return total


def top_kinds(records, top=3):
    counts = {}
    for record in records:
        name = record[KIND]
        counts[name] = counts.get(name, 0) + 1
    ranked = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:top]
    return [[name, count] for name, count in ranked]


def f1(got, want):
    got_ids = {hit["id"] for hit in got}
    want_ids = {hit["id"] for hit in want}
    if not want_ids:
        return 1.0 if not got_ids else 0.0
    if not got_ids:
        return 0.0
    common = len(got_ids & want_ids)
    if not common:
        return 0.0
    precision = common / len(got_ids)
    recall = common / len(want_ids)
    return 2 * precision * recall / (precision + recall)


def ids(hits):
    return [hit["id"] for hit in hits]


def tuples(hits):
    return [(hit["id"], hit[LEVEL], hit["score"], hit[HIT_NUM]) for hit in hits]



def test_batch_counts_clean_and_malformed():
    lines = make_lines(11, 40) + bad_lines()
    state = pipeline.build(lines)
    report = pipeline.summarize(state)
    assert report[CLIPS] == 40
    assert report["rejected"] == len(bad_lines())
    assert report["total"] == len(lines)
    assert sum(report["reject_reasons"].values()) == len(bad_lines())


def test_request_shape_and_order():
    lines = make_lines(12, 60)
    state = pipeline.build(lines)
    spec = {'tier': 'h180', 'min_score': 250, 'limit': 5}
    answer = pipeline.plan(state, spec)
    assert answer["ok"] is True
    hits = answer["hits"]
    assert isinstance(hits, list) and len(hits) == spec["limit"]
    for hit in hits:
        assert set(hit) == {"id", LEVEL, "score", HIT_NUM}
        assert isinstance(hit["id"], str)
        assert hit[LEVEL] == spec[LEVEL]
        assert isinstance(hit["score"], int) and not isinstance(hit["score"], bool)
        assert isinstance(hit[HIT_NUM], int) and not isinstance(hit[HIT_NUM], bool)
    order = [(-hit["score"], hit["id"]) for hit in hits]
    assert order == sorted(order)
    assert ids(hits) == ids(reference_hits(parse_reference(lines), spec))


def test_score_floor_narrows_result():
    lines = make_lines(13, 80)
    records = parse_reference(lines)
    state = pipeline.build(lines)
    for spec in [{'tier': 'h72', 'min_score': 400, 'limit': 4}, {'tier': 'h360', 'min_score': 250, 'limit': 3}, {'tier': 'h1080', 'min_score': 700, 'limit': 6}]:
        got = ids(pipeline.plan(state, spec)["hits"])
        want = ids(reference_hits(records, spec))
        assert got == want, spec


def test_serialized_payload_roundtrips():
    lines = make_lines(14, 60) + bad_lines()
    records = parse_reference(lines)
    state = pipeline.build(lines)
    data = index.serialize(state["index"])
    assert isinstance(data, bytes) and data
    restored = index.deserialize(data)
    assert index.serialize(restored) == data
    for spec in [{'tier': 'h72', 'min_score': 400, 'limit': 4}, {'tier': 'h360', 'min_score': 250, 'limit': 3}, {'tier': 'h1080', 'min_score': 700, 'limit': 6}]:
        from_copy = query.run(restored, cache.Cache(8), spec)
        assert ids(from_copy) == ids(reference_hits(records, spec)), spec


def test_summary_schema_and_rendered_text():
    lines = make_lines(15, 50)
    state = pipeline.build(lines)
    assert pipeline.plan(state, {'tier': 'h180', 'min_score': 250, 'limit': 5})["ok"] is True
    report = pipeline.summarize(state)
    expected = {
        CLIPS,
        "rejected",
        "reject_reasons",
        "total",
        "indexed",
        "plans",
        "candidates",
        "cache_hits",
        "cache_misses",
        TOP,
        "version",
    }
    assert set(report) == expected
    assert report["version"] == "1"
    assert report["plans"] == 1
    assert report[CLIPS] == 50
    rendered = pipeline.text(state)
    parsed = json.loads(rendered)
    assert parsed == report
    assert parsed[TOP]
    for entry in parsed[TOP]:
        assert isinstance(entry, list) and len(entry) == 2
        assert isinstance(entry[0], str) and isinstance(entry[1], int)
