"""Request validation and result assembly.

A request is a plain dict carrying exactly the three documented keys, with a
known tier, an integer score floor in ``0..1000`` (booleans are not integers
here) and an integer limit in ``1..50``.  :func:`lres.pipeline.plan` validates
before touching any state, so a rejected request moves neither counters,
cache, meter nor the serialised structure.

Assembly walks the tier posting list, which :mod:`lres.index` already ordered
best first with the mesh name breaking ties.  It charges one unit per posting
entry examined and stops as soon as the score drops below the floor or the
limit is filled, so request cost follows the answer head rather than the
whole record table.  The cached value is the canonical answer; every returned
list and hit dict is a fresh copy.
"""

from __future__ import annotations

from . import Meter
from . import index as index_mod

SCORE_MAX = 1000
LIMIT_MAX = 50

_FIELDS = ("tier", "min_score", "limit")


def _is_plain_int(value):
    # type(x) is int excludes bool (bool is a subclass of int).
    return type(value) is int


def validate(spec):
    """Return ``(ok, reason)`` for a request."""
    if not isinstance(spec, dict):
        return False, "bad_spec"
    if set(spec) != set(_FIELDS):
        return False, "bad_keys"
    tier = spec["tier"]
    if not isinstance(tier, str) or tier not in index_mod.LEVEL_BY_NAME:
        return False, "bad_tier"
    floor = spec["min_score"]
    if not _is_plain_int(floor) or not 0 <= floor <= SCORE_MAX:
        return False, "bad_floor"
    limit = spec["limit"]
    if not _is_plain_int(limit) or not 1 <= limit <= LIMIT_MAX:
        return False, "bad_limit"
    return True, ""


def _hit(record, name, score):
    return {
        "id": record["mesh"],
        "tier": name,
        "score": int(score),
        "ms": record["ms"],
    }


def _copy_hits(hits):
    return [dict(hit) for hit in hits]


def run(index, cache, spec, meter=None):
    """Assemble the hits for a validated request."""
    meter = meter if meter is not None else Meter()
    name = spec["tier"]
    limit = spec["limit"]
    floor = spec["min_score"]
    level = index_mod.LEVEL_BY_NAME[name]

    cached = cache.get(spec)
    if cached is not None:
        return _copy_hits(cached)

    by_id = index["by_id"]
    hits = []
    for rid in index["postings"][name]:
        record = by_id[rid]
        score = index_mod.score_of(record, level)
        meter.charge(1)
        if score < floor:
            # The list is descending by score: every later entry is weaker.
            break
        hits.append(_hit(record, name, score))
        if len(hits) >= limit:
            break
    cache.put(spec, hits)
    return _copy_hits(hits)
