"""Redis-backed sliding-window reservations shared by all application workers."""

import uuid
from typing import Optional, Tuple

from redis.asyncio import Redis

_RESERVE = """
local time = redis.call('TIME')
local now = time[1] * 1000 + math.floor(time[2] / 1000)
local window = tonumber(ARGV[1])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - window)
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[2]) then
    local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
    return math.max(1, math.ceil((tonumber(oldest[2]) + window - now) / 1000))
end
redis.call('ZADD', KEYS[1], now, ARGV[3])
redis.call('PEXPIRE', KEYS[1], window + tonumber(ARGV[4]) + 1000)
return 0
"""

_START_SEND = """
local time = redis.call('TIME')
local now = time[1] * 1000 + math.floor(time[2] / 1000)
local window = tonumber(ARGV[1])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - window)
if not redis.call('ZSCORE', KEYS[1], ARGV[2]) then
    return 0
end
redis.call('ZADD', KEYS[1], now + tonumber(ARGV[3]), ARGV[2])
redis.call('PEXPIRE', KEYS[1], window + tonumber(ARGV[3]) + 1000)
return 1
"""


class RedisRateLimiter:
    def __init__(
        self,
        redis_url: str,
        name: str,
        limit: int,
        window_seconds: int,
        grace_seconds: int,
    ):
        self.redis_url = redis_url
        self.name = name
        self.limit = limit
        self.window_ms = window_seconds * 1000
        self.grace_ms = grace_seconds * 1000

    def _key(self, key: str) -> str:
        return f"canchat:rate-limit:{self.name}:{key}"

    def _client(self) -> Redis:
        return Redis.from_url(
            self.redis_url, socket_connect_timeout=2, socket_timeout=2
        )

    async def reserve(self, key: str) -> Tuple[Optional[int], Optional[str]]:
        token = uuid.uuid4().hex
        async with self._client() as client:
            retry_after = await client.eval(
                _RESERVE,
                1,
                self._key(key),
                self.window_ms,
                self.limit,
                token,
                self.grace_ms,
            )
        return (int(retry_after), None) if retry_after else (None, token)

    async def start_send(self, key: str, token: str) -> bool:
        # Keep the reservation for a full window after the send timeout could end.
        async with self._client() as client:
            return bool(
                await client.eval(
                    _START_SEND, 1, self._key(key), self.window_ms, token, self.grace_ms
                )
            )

    async def release(self, key: str, token: str) -> None:
        async with self._client() as client:
            await client.zrem(self._key(key), token)
