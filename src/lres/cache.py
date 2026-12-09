"""Bounded store for assembled request results.

The key of an entry is the tier and the limit: the two things that decide how
long a result list may be.  When the store is full one resident is dropped so a
burst of distinct requests cannot grow it without bound; dropping the lowest
key keeps admission simple while the popularity of requests is still moving.

Values are handed back exactly as they were stored.
"""

from __future__ import annotations

class Cache:
    """A small key/value store with a bounded resident count."""

    def __init__(self, capacity=8):
        self.capacity = int(capacity)
        self._data = {}
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key_of(spec):
        return (spec.get("tier"), spec.get("limit"))

    def get(self, spec):
        key = self.key_of(spec)
        if key in self._data:
            self.hits += 1
            return self._data[key]
        self.misses += 1
        return None

    def put(self, spec, value):
        key = self.key_of(spec)
        if key not in self._data and len(self._data) > self.capacity:
            victims = sorted(self._data, key=repr)
            self._data.pop(victims[0])
        self._data[key] = value

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data)}

    def keys(self):
        return sorted(self._data, key=repr)
