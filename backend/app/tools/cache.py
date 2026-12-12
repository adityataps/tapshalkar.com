import asyncio
import time
import weakref
from dataclasses import dataclass
from typing import Awaitable, Callable


@dataclass
class CacheEntry:
    value: dict
    expires_at: float
    collected_at: float


class AsyncTTLCache:
    """Per-instance cache; coalesce refreshes and label bounded stale fallbacks."""

    def __init__(self, max_entries: int = 128):
        self.entries: dict[str, CacheEntry] = {}
        self.locks: weakref.WeakValueDictionary[str, asyncio.Lock] = weakref.WeakValueDictionary()
        self.max_entries = max_entries

    async def get(
        self, key: str, load: Callable[[], Awaitable[dict]], ttl: int = 120, stale_ttl: int = 3600
    ) -> dict:
        async with self.locks.setdefault(key, asyncio.Lock()):
            now = time.monotonic()
            cached = self.entries.get(key)
            if cached and cached.expires_at > now:
                return {**cached.value, "cache_status": "hit"}
            try:
                value = await load()
            except Exception:
                if cached and now - cached.collected_at < stale_ttl:
                    return {**cached.value, "cache_status": "stale"}
                raise
            if len(self.entries) >= self.max_entries and key not in self.entries:
                oldest = min(self.entries, key=lambda k: self.entries[k].collected_at)
                del self.entries[oldest]
            self.entries[key] = CacheEntry(value, now + ttl, now)
            return {**value, "cache_status": "miss"}
