"""令牌桶限流器 — 支持多源独立限流与 CORE 日配额追踪"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)


@dataclass
class QuotaInfo:
    daily_limit: int
    daily_used: int = 0
    last_reset: datetime = datetime.now()
    limit_header: str = ""  # 响应头中的日配额字段名


class TokenBucket:
    """线程安全的令牌桶限流器"""

    def __init__(self, rate: float, burst: int | None = None):
        self.rate = rate  # 令牌/秒
        self.burst = burst or max(int(rate), 1)
        self._tokens = float(self.burst)
        self._last_refill = time.monotonic()
        self._lock = threading.Lock()

    def acquire(self, tokens: int = 1) -> float:
        """
        获取 tokens 个令牌，返回需要等待的秒数。
        返回 0 表示无需等待。
        """
        with self._lock:
            now = time.monotonic()
            elapsed = now - self._last_refill
            self._tokens = min(self._tokens + elapsed * self.rate, float(self.burst))
            self._last_refill = now

            if self._tokens >= tokens:
                self._tokens -= tokens
                return 0.0

            wait = (tokens - self._tokens) / self.rate
            self._tokens = 0.0
            return wait

    def wait_and_acquire(self, tokens: int = 1) -> None:
        wait = self.acquire(tokens)
        if wait > 0:
            time.sleep(wait)

    def reset(self) -> None:
        with self._lock:
            self._tokens = float(self.burst)
            self._last_refill = time.monotonic()

    @property
    def available(self) -> float:
        with self._lock:
            now = time.monotonic()
            elapsed = now - self._last_refill
            return min(self._tokens + elapsed * self.rate, float(self.burst))


class DailyQuotaTracker:
    """日配额追踪器（CORE API 1000 tokens/天）"""

    def __init__(self, daily_limit: int):
        self.daily_limit = daily_limit
        self._used_today = 0
        self._last_date = datetime.now().date()
        self._lock = threading.Lock()

    def can_proceed(self, cost: int = 1) -> bool:
        self._reset_if_new_day()
        with self._lock:
            return (self._used_today + cost) <= self.daily_limit

    def consume(self, cost: int = 1) -> bool:
        self._reset_if_new_day()
        with self._lock:
            if self._used_today + cost > self.daily_limit:
                return False
            self._used_today += cost
            return True

    def remaining(self) -> int:
        self._reset_if_new_day()
        with self._lock:
            return max(0, self.daily_limit - self._used_today)

    def used(self) -> int:
        self._reset_if_new_day()
        with self._lock:
            return self._used_today

    def update_from_headers(self, limit_header: str, remaining_header: str) -> None:
        """从 API 响应头中同步配额状态 (CORE: X-RateLimit-Limit / X-RateLimit-Remaining)"""
        # 响应头值是字符串，需要解析
        self._reset_if_new_day()

    def _reset_if_new_day(self) -> None:
        today = datetime.now().date()
        if today != self._last_date:
            with self._lock:
                self._used_today = 0
                self._last_date = today
                logger.info("日配额已重置，今日限额: %d", self.daily_limit)


class RateLimiter:
    """多源限流管理器"""

    def __init__(self):
        self._buckets: dict[str, TokenBucket] = {}
        self._quotas: dict[str, DailyQuotaTracker] = {}

    def register_source(self, name: str, rate: float, daily_limit: int = 0) -> None:
        self._buckets[name] = TokenBucket(rate)
        if daily_limit > 0:
            self._quotas[name] = DailyQuotaTracker(daily_limit)

    def wait(self, source_name: str, cost: int = 1) -> bool:
        """等待直到可以发送请求，日配额耗尽返回 False"""
        if source_name in self._quotas:
            if not self._quotas[source_name].consume(cost):
                logger.error("[%s] 日配额已耗尽！", source_name)
                return False

        if source_name in self._buckets:
            self._buckets[source_name].wait_and_acquire(cost)
        return True

    def remaining_quota(self, source_name: str) -> int | None:
        if source_name in self._quotas:
            return self._quotas[source_name].remaining()
        return None