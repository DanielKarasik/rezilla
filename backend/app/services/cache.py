import json, time
from typing import Any


class TTLCache:
    def __init__(self, ttl: int = 172800, redis_url: str = ''):
        self.ttl, self.values, self.redis = ttl, {}, None
        if redis_url:
            try:
                from redis.asyncio import Redis
                self.redis = Redis.from_url(redis_url, decode_responses=True)
            except Exception:
                self.redis = None

    async def get(self, key: str) -> Any:
        if self.redis:
            try:
                value = await self.redis.get(key)
                return json.loads(value) if value else None
            except Exception:
                pass
        row = self.values.get(key)
        if not row or row[0] <= time.monotonic():
            self.values.pop(key, None)
            return None
        return row[1]

    async def set(self, key: str, value: Any, ttl: int | None = None):
        expires_in = self.ttl if ttl is None else max(1, ttl)
        if self.redis:
            try:
                await self.redis.set(key, json.dumps(value), ex=expires_in)
                return
            except Exception:
                pass
        self.values[key] = (time.monotonic() + expires_in, value)
