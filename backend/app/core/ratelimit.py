"""
Per-user sliding-window rate limiting.

State lives in process memory, like the WebSocket rooms in websocket/manager.py —
move both to Redis before running more than one worker.
"""
import time
from collections import deque

from fastapi import HTTPException


class RateLimiter:
    def __init__(self, limit: int, window_seconds: float = 60.0, what: str = "code runs"):
        self.what = what
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = {}

    def check(self, key) -> None:
        """Record a hit for `key`; raise 429 when it is over the limit."""
        now = time.monotonic()
        for k in [k for k, q in self._hits.items() if q[-1] <= now - self.window]:
            del self._hits[k]
        hits = self._hits.setdefault(str(key), deque())
        while hits and hits[0] <= now - self.window:
            hits.popleft()
        if len(hits) >= self.limit:
            raise HTTPException(
                429, f"Too many {self.what}. Wait a few seconds and try again.",
                headers={"Retry-After": str(int(hits[0] + self.window - now) + 1)},
            )
        hits.append(now)


code_runs = RateLimiter(limit=30)
# Separate budget, so a burst of test runs can never block the final submission
final_submissions = RateLimiter(limit=60)
# Each one costs money
ai_requests = RateLimiter(limit=10, what="AI requests")
# Normally ~20 a minute; the headroom is for catching up after a lost connection
edit_batches = RateLimiter(limit=300, what="updates")
