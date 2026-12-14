"""Fixed-window rate limiting per key (for example, per user).

Counts are kept in memory, so each process (pod) has its own budget and a
restart resets it. That is enough to stop a user submitting in a loop.
"""

import math
import threading
import time
from typing import Dict, Optional, Tuple


class RateLimiter:
    def __init__(self, name: str, limit: int, window_seconds: int):
        self.name = name
        self.limit = limit
        self.window_seconds = window_seconds
        # key -> (window start, count)
        self._windows: Dict[str, Tuple[float, int]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str) -> Optional[int]:
        """Count one request for key.

        Returns None if it is allowed, or the seconds until the window resets
        if the limit has been reached.
        """
        retry_after, _ = self.reserve(key)
        return retry_after

    def reserve(self, key: str) -> Tuple[Optional[int], Optional[float]]:
        """Reserve a hit and return (retry delay, window token)."""
        with self._lock:
            now = time.monotonic()
            self._drop_expired(now)

            window_start, count = self._windows.get(key, (now, 0))
            if count >= self.limit:
                return (
                    max(1, math.ceil(self.window_seconds - (now - window_start))),
                    None,
                )

            self._windows[key] = (window_start, count + 1)
            return None, window_start

    def release(self, key: str, window_start: float) -> None:
        """Release a reservation without changing a later window."""
        with self._lock:
            window = self._windows.get(key)
            if window is not None and window[0] == window_start:
                self._windows[key] = (window_start, max(0, window[1] - 1))

    def _drop_expired(self, now: float) -> None:
        """Forget windows that have ended, so memory doesn't grow forever."""
        expired = [
            key
            for key, (window_start, _) in self._windows.items()
            if now - window_start >= self.window_seconds
        ]
        for key in expired:
            del self._windows[key]
