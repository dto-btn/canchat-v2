"""Unit tests for open_webui.utils.rate_limit.RateLimiter."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from open_webui.utils import rate_limit
from open_webui.utils.rate_limit import RateLimiter


@pytest.fixture()
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(rate_limit.time, "monotonic", lambda: now[0])
    return now


class TestRateLimiter:
    def test_allows_up_to_the_limit(self, clock):
        limiter = RateLimiter("test", limit=3, window_seconds=60)

        assert [limiter.hit("user-1") for _ in range(3)] == [None, None, None]

    def test_blocks_over_the_limit_with_seconds_left(self, clock):
        limiter = RateLimiter("test", limit=2, window_seconds=60)
        limiter.hit("user-1")
        limiter.hit("user-1")

        clock[0] += 15
        assert limiter.hit("user-1") == 45

    @pytest.mark.parametrize(
        "elapsed, expected", [(0.25, 3600), (3598.75, 2), (3599.75, 1)]
    )
    def test_retry_after_reaches_window_end(self, clock, elapsed, expected):
        limiter = RateLimiter("test", limit=1, window_seconds=3600)
        assert limiter.hit("user-1") is None

        clock[0] += elapsed
        retry_after = limiter.hit("user-1")

        assert retry_after == expected
        clock[0] += retry_after
        assert limiter.hit("user-1") is None

    def test_resets_after_the_window(self, clock):
        limiter = RateLimiter("test", limit=1, window_seconds=60)
        limiter.hit("user-1")
        assert limiter.hit("user-1") is not None

        clock[0] += 60
        assert limiter.hit("user-1") is None

    def test_window_does_not_slide_on_each_hit(self, clock):
        limiter = RateLimiter("test", limit=1, window_seconds=60)
        limiter.hit("user-1")
        clock[0] += 50
        limiter.hit("user-1")  # blocked, must not restart the window

        clock[0] += 10
        assert limiter.hit("user-1") is None

    def test_keys_are_counted_separately(self, clock):
        limiter = RateLimiter("test", limit=1, window_seconds=60)
        limiter.hit("user-1")

        assert limiter.hit("user-2") is None

    def test_release_restores_capacity_after_rejected_hits(self, clock):
        limiter = RateLimiter("test", limit=1, window_seconds=60)
        retry_after, reservation = limiter.reserve("user-1")
        assert retry_after is None
        assert reservation is not None

        assert limiter.hit("user-1") == 60
        assert limiter.hit("user-1") == 60
        limiter.release("user-1", reservation)
        assert limiter.hit("user-1") is None

    def test_release_does_not_change_a_new_window(self, clock):
        limiter = RateLimiter("test", limit=1, window_seconds=60)
        _, reservation = limiter.reserve("user-1")
        assert reservation is not None

        clock[0] += 60
        assert limiter.hit("user-1") is None
        limiter.release("user-1", reservation)
        assert limiter.hit("user-1") == 60

    def test_concurrent_reservations_cannot_exceed_limit(self, clock):
        limiter = RateLimiter("test", limit=5, window_seconds=60)
        barrier = Barrier(10)

        def reserve():
            barrier.wait()
            return limiter.reserve("user-1")

        with ThreadPoolExecutor(max_workers=10) as pool:
            results = list(pool.map(lambda _: reserve(), range(10)))

        assert sum(retry_after is None for retry_after, _ in results) == 5
        assert sum(retry_after == 60 for retry_after, _ in results) == 5

    def test_forgets_expired_windows(self, clock):
        limiter = RateLimiter("test", limit=1, window_seconds=60)
        for user in range(100):
            limiter.hit(f"user-{user}")

        clock[0] += 60
        limiter.hit("someone-new")

        assert list(limiter._windows) == ["someone-new"]
