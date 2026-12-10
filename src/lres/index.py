"""Residency estimates and detail tier postings.

Every accepted record is filed under exactly the tiers it can actually serve
(its footprint ``w*h``, triangle count and duration all fit the tier budget).
Each posting list is kept ordered by descending clamped integer score with the
mesh name as the tie breaker -- the same order the independent reference sorts
in -- so a request walks the head of one short list and stops at the floor or
the limit instead of scanning the whole table.

The score is the ground-truth slack formula, clamped to ``0..1000``; it can
never exceed :data:`SCORE_MAX`.

Serialisation is a compact, self-describing binary encoding of the records
only.  The posting lists are a pure function of the records and the fixed
level table, so they are rebuilt on load.  There is no wall-clock or other
volatile field: the same index always yields the same bytes and a
deserialised index rewrites byte for byte what was written.

One meter unit is charged per accepted record while the index is built;
walking a posting list is charged by the query stage per entry examined.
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
_VERSION = 1
_KIND_CODE = {name: position for position, name in enumerate(KINDS)}


def score_of(record, level):
    """Predicted score for one record at one tier, a clamped 0-1000 integer.

    This is the exact integer formula used by the independent reference
    reader (floor division on each budget slack, then a quarter of the sum).
    """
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
    """File every record under each tier it can serve; one unit per record."""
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
        # Stable sort: equal (score, mesh) keys keep acceptance order, which
        # is exactly the reference's stable ordering over the parsed rows.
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
    """Write the index out as deterministic, compact bytes."""
    out = bytearray()
    out += _MAGIC
    out.append(_VERSION)
    records = index["records"]
    out += _encode_varint(len(records))
    for record in records:
        out += _encode_varint(int(record["id"]))
        name = record["mesh"].encode("utf-8")
        out += _encode_varint(len(name))
        out += name
        out.append(_KIND_CODE[record["anim"]])
        out += _encode_varint(int(record["w"]))
        out += _encode_varint(int(record["h"]))
        out += _encode_varint(int(record["tris"]))
        out += _encode_varint(int(record["ms"]))
    return bytes(out)


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    if not isinstance(data, (bytes, bytearray)) or data[:4] != _MAGIC:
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
        mesh = bytes(data[position:position + name_len]).decode("utf-8")
        position += name_len
        anim = KINDS[data[position]]
        position += 1
        w, position = _decode_varint(data, position)
        h, position = _decode_varint(data, position)
        tris, position = _decode_varint(data, position)
        ms, position = _decode_varint(data, position)
        records.append(
            {"id": rid, "mesh": mesh, "anim": anim,
             "w": w, "h": h, "tris": tris, "ms": ms}
        )
    return build(records)
