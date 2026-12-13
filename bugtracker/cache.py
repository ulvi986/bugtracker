"""In-memory LRU cache with time-to-live (works like a tiny Redis).

Pattern used: CACHE-ASIDE.
  read : look in cache -> on miss load from DB and store it
  write: write to DB -> invalidate the affected cache keys
"""
import threading
import time
from collections import OrderedDict
from typing import Callable

_MISSING = object()


class TTLCache:
    def __init__(self, max_size: int = 256, ttl_seconds: float = 30.0, clock: Callable = time.monotonic):
        if max_size <= 0:
            raise ValueError("max_size must be positive")
        self.max_size = max_size
        self.ttl = ttl_seconds
        self._clock = clock
        self._data: OrderedDict = OrderedDict()   # key -> (expires_at, value)
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0
        self.evictions = 0

    def get(self, key, default=None):
        with self._lock:
            item = self._data.get(key, _MISSING)
            if item is _MISSING or item[0] < self._clock():
                if item is not _MISSING:
                    del self._data[key]          # expired
                self.misses += 1
                return default
            self._data.move_to_end(key)          # mark as recently used
            self.hits += 1
            return item[1]

    def set(self, key, value) -> None:
        with self._lock:
            self._data[key] = (self._clock() + self.ttl, value)
            self._data.move_to_end(key)
            while len(self._data) > self.max_size:
                self._data.popitem(last=False)   # evict least recently used
                self.evictions += 1

    def get_or_load(self, key, loader: Callable):
        value = self.get(key, _MISSING)
        if value is _MISSING:
            value = loader()
            self.set(key, value)
        return value

    def invalidate_prefix(self, prefix: str) -> int:
        with self._lock:
            keys = [k for k in self._data if str(k).startswith(prefix)]
            for k in keys:
                del self._data[k]
            return len(keys)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()

    def stats(self) -> dict:
        with self._lock:
            total = self.hits + self.misses
            return {
                "size": len(self._data),
                "max_size": self.max_size,
                "ttl_seconds": self.ttl,
                "hits": self.hits,
                "misses": self.misses,
                "evictions": self.evictions,
                "hit_rate": round(self.hits / total, 3) if total else 0.0,
            }
