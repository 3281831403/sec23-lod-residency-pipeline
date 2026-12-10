"""Run summary.

The summary is the only thing most operators look at, so it stays small and
flat: counters plus the busiest animation kinds.  It carries no wall clock
reading and every map/list is ordered deterministically, so the same state
always renders the same text and two runs over the same batch compare byte
for byte.
"""

from __future__ import annotations

import json


def build(state):
    """Collect the counters for a run."""
    stats = state["stats"]

    per_kind = {}
    for record in state["records"]:
        name = record["anim"]
        per_kind[name] = per_kind.get(name, 0) + 1
    busiest = sorted(per_kind.items(), key=lambda pair: (-pair[1], pair[0]))[:3]

    accepted = int(stats.get("accepted", 0))
    rejected = int(stats.get("rejected", 0))
    cache_stats = state["cache"].stats()
    return {
        "meshes": accepted,
        "rejected": rejected,
        "reject_reasons": dict(sorted(stats.get("reject_reasons", {}).items())),
        "total": accepted + rejected,
        "indexed": int(state["index"].get("indexed", 0)),
        "plans": int(stats.get("plans", 0)),
        "candidates": int(stats.get("candidates", 0)),
        "cache_hits": int(cache_stats["hits"]),
        "cache_misses": int(cache_stats["misses"]),
        "top_anims": [[name, count] for name, count in busiest],
        "version": "1",
    }


def render(report):
    """Render a summary as deterministic JSON text."""
    return json.dumps(report, indent=1)
