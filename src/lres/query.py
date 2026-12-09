"""Request validation and result assembly.

A request must be a plain dict carrying exactly the three documented keys,
with a known tier, an integer score floor inside 0-1000 and an integer limit
inside 1-50.  A rejected request is reported as ``{"ok": False, ...}`` and
touches neither the cache, the counters nor any meter, so it cannot disturb a
run's stats or its serialised output.

Assembly walks the tier posting list -- already ordered best first with the
mesh name breaking ties -- and stops as soon as the score floor is reached or
the limit is filled.  Only entries actually examined are charged, one unit
each, so the cost of a request is the length of its answer rather than the
size of the table.
"""

from __future__ import annotations

from . import Meter
from . import index as index_mod

SCORE_MAX = 1000
LIMIT_MAX = 50

_FIELDS = ("tier", "min_score", "limit")


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def validate(spec):
    """Return ``(ok, reason)`` for a request."""
    if not isinstance(spec, dict):
        return False, "bad_spec"
    if set(spec) != set(_FIELDS):
        return False, "bad_keys"
    if not isinstance(spec["tier"], str) or spec["tier"] not in index_mod.LEVEL_BY_NAME:
        return False, "bad_tier"
    floor = spec["min_score"]
    if not _is_int(floor) or not 0 <= floor <= SCORE_MAX:
        return False, "bad_floor"
    limit = spec["limit"]
    if not _is_int(limit) or not 1 <= limit <= LIMIT_MAX:
        return False, "bad_limit"
    return True, ""


def _hit(record, name, score):
    return {
        "id": record["mesh"],
        "tier": name,
        "score": int(score),
        "ms": record["ms"],
    }


def run(index, cache, spec, meter=None):
    """Assemble the hits for a validated request."""
    meter = meter if meter is not None else Meter()
    name = spec["tier"]
    limit = spec["limit"]
    floor = spec["min_score"]
    level = index_mod.LEVEL_BY_NAME[name]

    cached = cache.get(spec)
    if cached is not None:
        return list(cached)

    by_id = index["by_id"]
    hits = []
    for rid in index["postings"][name]:
        record = by_id[rid]
        score = index_mod.score_of(record, level)
        meter.charge(1)
        if score < floor:
            break
        hits.append(_hit(record, name, score))
        if len(hits) >= limit:
            break
    cache.put(spec, hits)
    return list(hits)
