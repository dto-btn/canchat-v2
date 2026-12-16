"""Integration tests against an isolated Redis supplied via TEST_REDIS_URL."""

import asyncio
import os
import uuid

import pytest
from redis.asyncio import Redis

from open_webui.utils.redis_rate_limit import RedisRateLimiter


@pytest.fixture
def redis_url():
    url = os.environ.get("TEST_REDIS_URL")
    if not url:
        pytest.skip("Set TEST_REDIS_URL to an isolated Redis instance")
    return url


def test_shared_limit_concurrent_reservations_and_release(redis_url):
    async def run():
        name = f"test-{uuid.uuid4().hex}"
        first = RedisRateLimiter(redis_url, name, 5, 3600, 60)
        second = RedisRateLimiter(redis_url, name, 5, 3600, 60)
        try:
            results = await asyncio.gather(
                *(limiter.reserve("user-1") for limiter in [first, second] * 10)
            )
            accepted = [token for retry, token in results if retry is None]
            assert len(accepted) == 5
            assert len(set(accepted)) == 5
            assert all(
                3599 <= retry <= 3600 for retry, _ in results if retry is not None
            )
            assert (await second.reserve("user-2"))[0] is None

            await second.release("user-1", accepted[0])
            assert (await first.reserve("user-1"))[0] is None
            await second.release("user-1", accepted[0])
            assert (await first.reserve("user-1"))[0] is not None
        finally:
            async with Redis.from_url(redis_url) as client:
                await client.delete(first._key("user-1"), first._key("user-2"))

    asyncio.run(run())


def test_sliding_window_and_dispatch_grace(redis_url):
    async def run():
        limiter = RedisRateLimiter(redis_url, f"test-{uuid.uuid4().hex}", 2, 3600, 60)
        key = limiter._key("user-1")
        try:
            _, first = await limiter.reserve("user-1")
            _, second = await limiter.reserve("user-1")
            assert first is not None and second is not None
            async with Redis.from_url(redis_url) as client:
                seconds, microseconds = await client.time()
                now = seconds * 1000 + microseconds // 1000
                await client.zadd(key, {first: now - 3594_250, second: now - 1000})

            retry, _ = await limiter.reserve("user-1")
            assert retry == 6
            async with Redis.from_url(redis_url) as client:
                await client.zadd(key, {first: now - 3600_001})
            retry, third = await limiter.reserve("user-1")
            assert retry is None and third is not None
            assert await limiter.start_send("user-1", third)
            async with Redis.from_url(redis_url) as client:
                score = await client.zscore(key, third)
                seconds, microseconds = await client.time()
                current = seconds * 1000 + microseconds // 1000
            assert current + 59_000 <= score <= current + 60_000

            await limiter.release("user-1", first)
            assert (await limiter.reserve("user-1"))[0] is not None
            assert not await limiter.start_send("user-1", first)
        finally:
            async with Redis.from_url(redis_url) as client:
                await client.delete(key)

    asyncio.run(run())
