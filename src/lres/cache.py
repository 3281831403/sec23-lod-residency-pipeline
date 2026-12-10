"""Bounded store for assembled request results.

The key of an entry is the whole request shape -- tier, score floor and
limit -- because all three decide the answer.  The store is bounded by
``capacity`` residents and evicts the least recently used entry, so a burst
of distinct requests cannot grow it without bound and behaviour stays
deterministic.  A capacity of zero keeps nothing at all: every request is
answered from the index.

Stored values are the canonical answers; :mod:`lres.query` hands callers
copies, so mutating a returned list or hit dict can never poison the store.
"""

from __future__ import annotations

from collections import OrderedDict


class Cache:
    """A small key/value store with a bounded resident count (LRU)."""

    def __init__(self, capacity=8):
        self.capacity = int(capacity)
        self._data = OrderedDict()
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key_of(spec):
        return (spec.get("tier"), spec.get("min_score"), spec.get("limit"))

    def get(self, spec):
        key = self.key_of(spec)
        if key in self._data:
            self.hits += 1
            self._data.move_to_end(key)
            return self._data[key]
        self.misses += 1
        return None

    def put(self, spec, value):
        key = self.key_of(spec)
        if key in self._data:
            self._data[key] = value
            self._data.move_to_end(key)
            return
        if self.capacity <= 0:
            return
        self._data[key] = value
        while len(self._data) > self.capacity:
            self._data.popitem(last=False)

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data)}

    def keys(self):
        return list(self._data.keys())
