"""Residency estimates and detail tier postings.

A record is filed under a tier only when it can actually serve that tier
(its footprint, triangle count and duration all fit the tier budget).  Each
posting list is kept ordered by descending score with the mesh name as a tie
breaker, so a request can walk the head of one short list and stop as soon as
the score floor is reached instead of scanning the whole table.

The score is a clamped 0-1000 integer built from how much of each tier budget
the record leaves unused, so it can never exceed :data:`SCORE_MAX`.

Serialisation is a compact, self describing binary format with no wall clock
field: the same index always produces the same bytes, and a deserialised
index rewrites byte for byte what was written.

One unit is charged per accepted record while the index is built.
"""

from __future__ import annotations

from . import Meter
from .ingest import KINDS

LEVELS = (
    {"name": 'h72', "px": 9216, 'tris': 15000, 'ms': 8},
    {"name": 'h180', "px": 57600, 'tris': 40000, 'ms': 16},
    {"name": 'h360', "px": 230400, 'tris': 120000, 'ms': 32},
    {"name": 'h720', "px": 921600, 'tris': 480000, 'ms': 64},
    {"name": 'h1080', "px": 2073600, 'tris': 1920000, 'ms': 128},
)

LEVEL_BY_NAME = {level["name"]: level for level in LEVELS}
LEVEL_NAMES = tuple(level["name"] for level in LEVELS)

SCORE_MAX = 1000

_MAGIC = b"RTP1"
_VERSION = 2
_KIND_CODE = {name: position for position, name in enumerate(KINDS)}


def score_of(record, level):
    """Predicted score for one record at one tier, a 0-1000 integer."""
    area = record["w"] * record["h"]
    area_slack = (level["px"] - area) * 1000 // level["px"]
    layer_slack = (level["tris"] - record["tris"]) * 1000 // level["tris"]
    time_slack = (level["ms"] - record["ms"]) * 1000 // level["ms"]
    score = 1000 - (area_slack + layer_slack + time_slack) // 4
    if score < 0:
        return 0
    if score > SCORE_MAX:
        return SCORE_MAX
    return score


def feeds(record, level):
    """True when this record can serve the tier at all."""
    return (
        record["w"] * record["h"] <= level["px"]
        and record["tris"] <= level["tris"]
        and record["ms"] <= level["ms"]
    )


def _structure(records, postings):
    return {
        "records": list(records),
        "levels": [dict(level) for level in LEVELS],
        "postings": postings,
        "by_id": {record["id"]: record for record in records},
        "indexed": sum(len(ids) for ids in postings.values()),
    }


def build(records, meter=None):
    """File every record under every tier it can serve; one unit per record."""
    meter = meter if meter is not None else Meter()
    postings = {name: [] for name in LEVEL_NAMES}
    for record in records:
        meter.charge(1)
        for level in LEVELS:
            if feeds(record, level):
                postings[level["name"]].append(record["id"])
    structure = _structure(records, postings)
    by_id = structure["by_id"]
    for name in LEVEL_NAMES:
        ids = postings[name]
        level = LEVEL_BY_NAME[name]
        ids.sort(key=lambda rid: (-score_of(by_id[rid], level), by_id[rid]["mesh"]))
    return structure


def _encode_varint(value):
    chunks = bytearray()
    while value >= 0x80:
        chunks.append((value & 0x7F) | 0x80)
        value >>= 7
    chunks.append(value)
    return bytes(chunks)


def _decode_varint(data, position):
    value = 0
    shift = 0
    while True:
        byte = data[position]
        position += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, position
        shift += 7


def serialize(index):
    """Write the index out as deterministic bytes."""
    out = bytearray()
    out += _MAGIC
    out.append(_VERSION)
    records = index["records"]
    out += _encode_varint(len(records))
    for record in records:
        out += _encode_varint(record["id"])
        name = record["mesh"].encode("utf-8")
        out += _encode_varint(len(name))
        out += name
        out.append(_KIND_CODE[record["anim"]])
        out += _encode_varint(record["w"])
        out += _encode_varint(record["h"])
        out += _encode_varint(record["tris"])
        out += _encode_varint(record["ms"])
    return bytes(out)


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    if data[:4] != _MAGIC:
        raise ValueError("unknown index payload")
    position = 4
    version = data[position]
    position += 1
    if version != _VERSION:
        raise ValueError("unsupported index version")
    count, position = _decode_varint(data, position)
    records = []
    for _ in range(count):
        rid, position = _decode_varint(data, position)
        name_len, position = _decode_varint(data, position)
        mesh = data[position:position + name_len].decode("utf-8")
        position += name_len
        anim = KINDS[data[position]]
        position += 1
        w, position = _decode_varint(data, position)
        h, position = _decode_varint(data, position)
        tris, position = _decode_varint(data, position)
        ms, position = _decode_varint(data, position)
        records.append(
            {"id": rid, "mesh": mesh, "anim": anim, "w": w, "h": h, "tris": tris, "ms": ms}
        )
    return build(records)
