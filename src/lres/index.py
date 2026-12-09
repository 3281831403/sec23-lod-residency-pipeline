"""Residency estimates and detail tier postings.

Every accepted record is filed under every tier, so a request can walk a
short list instead of the whole table.  The estimate is meant to be a percentage
of the tier budget that reaches the output.

Serialisation writes the whole structure out as JSON with one space of
indentation: easy to inspect by hand, which matters while the level table is
still moving.

One unit is charged per record and tier placement.
"""

from __future__ import annotations

import json
import time

from . import Meter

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

_MAGIC = "RTP1"


def score_of(record, level):
    """Predicted score for one record at one tier, as a percentage."""
    return round((record["w"] * record["h"] * record["tris"]) / (level["px"] * level["tris"]) * 1500, 3)


def feeds(record, level):
    """True when this record can serve the tier at all."""
    return True


def _structure(records, postings):
    return {
        "records": list(records),
        "levels": [dict(level) for level in LEVELS],
        "postings": postings,
        "indexed": sum(len(ids) for ids in postings.values()),
    }


def build(records, meter=None):
    """File every record under every tier; one unit per placement."""
    meter = meter if meter is not None else Meter()
    postings = {name: [] for name in LEVEL_NAMES}
    for record in records:
        for level in LEVELS:
            meter.charge(1)
            postings[level["name"]].append(record["id"])
    return _structure(records, postings)


def serialize(index):
    """Write the index out as bytes."""
    payload = {
        "magic": _MAGIC,
        "written_at": int(time.time() * 1000),
        "records": index["records"],
        "postings": index["postings"],
    }
    return json.dumps(payload, indent=1).encode("utf-8")


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    payload = json.loads(data.decode("utf-8"))
    if payload.get("magic") != _MAGIC:
        raise ValueError("unknown index payload")
    postings = {name: list(ids) for name, ids in payload["postings"].items()}
    return _structure(payload["records"], postings)
