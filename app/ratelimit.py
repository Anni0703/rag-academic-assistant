"""
Per-visitor question limits for a public deployment.

The free LLM plan allows a limited number of requests and tokens per day, so one
visitor (or a script) must not be able to use it all up. Each visitor - identified
by IP address, which uvicorn takes from Caddy's X-Forwarded-For header - may ask at
most QUESTIONS_PER_MINUTE questions per minute and QUESTIONS_PER_DAY per 24 hours.
Both limits are off (0) by default and switched on in the server's .env file.
Rejected questions are not counted. The counters live in memory, so they reset
when the server restarts, which is acceptable for this purpose.
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from app import config

MINUTE = 60.0
DAY = 24 * 3600.0


class QuestionLimiter:
    def __init__(self, per_minute: int, per_day: int):
        self.per_minute = max(0, per_minute)
        self.per_day = max(0, per_day)
        self._times: dict[str, deque] = defaultdict(deque)   # recent question times per visitor
        self._lock = threading.Lock()
        self._checks = 0

    @property
    def enabled(self) -> bool:
        return bool(self.per_minute or self.per_day)

    def check(self, visitor: str) -> str | None:
        """Record one question. Returns a message for the visitor if a limit is reached."""
        if not self.enabled:
            return None
        now = time.time()
        window = DAY if self.per_day else MINUTE
        with self._lock:
            times = self._times[visitor]
            while times and now - times[0] > window:
                times.popleft()
            if self.per_minute and sum(1 for t in times if now - t <= MINUTE) >= self.per_minute:
                return "You're asking questions very quickly. Please wait a minute and try again."
            if self.per_day and len(times) >= self.per_day:
                return (f"You've reached the limit of {self.per_day} questions in 24 hours. "
                        "Please try again later, or contact the department office.")
            times.append(now)
            self._checks += 1
            if self._checks % 500 == 0:               # forget visitors who have gone quiet
                for key in [k for k, v in self._times.items() if not v or now - v[-1] > window]:
                    del self._times[key]
        return None


limiter = QuestionLimiter(config.QUESTIONS_PER_MINUTE, config.QUESTIONS_PER_DAY)
