"""通用重试引擎 — 指数退避 + 429 Retry-After 解析 + 动态限流放大"""
from __future__ import annotations

import logging
import random
import time
from typing import Any, Callable, Optional

import requests

logger = logging.getLogger(__name__)


class RetryConfig:
    def __init__(
        self,
        max_retries: int = 3,
        base_delay: float = 1.0,
        max_delay: float = 60.0,
        backoff_factor: float = 2.0,
        jitter: bool = True,
        retry_on_status: tuple[int, ...] = (429, 500, 502, 503, 504),
        retry_on_exceptions: tuple[type[BaseException], ...] = (
            requests.ConnectionError,
            requests.Timeout,
        ),
    ):
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.backoff_factor = backoff_factor
        self.jitter = jitter
        self.retry_on_status = retry_on_status
        self.retry_on_exceptions = retry_on_exceptions


class RetryEngine:
    """通用重试引擎，支持动态 429 退避放大"""

    def __init__(self, config: RetryConfig):
        self.config = config
        self._consecutive_429 = 0
        self._429_amplifier = 1.0

    def execute(
        self,
        func: Callable[[], requests.Response],
        source_name: str = "unknown",
    ) -> Optional[requests.Response]:
        last_exception: Optional[Exception] = None

        for attempt in range(self.config.max_retries + 1):
            try:
                resp = func()

                if resp.status_code == 429:
                    self._consecutive_429 += 1
                    self._429_amplifier = min(self._429_amplifier * 1.5, 10.0)
                    retry_after = self._parse_retry_after(resp)
                    delay = (retry_after if retry_after > 0
                             else self._calc_delay(attempt) * self._429_amplifier)
                    logger.warning(
                        "[%s] 429 rate-limited (attempt %d/%d), "
                        "amplifier=%.1fx, sleeping %.1fs",
                        source_name, attempt + 1, self.config.max_retries,
                        self._429_amplifier, delay,
                    )
                    time.sleep(delay)
                    continue

                if resp.status_code in self.config.retry_on_status:
                    logger.warning(
                        "[%s] HTTP %d (attempt %d/%d)",
                        source_name, resp.status_code, attempt + 1,
                        self.config.max_retries,
                    )
                    if attempt < self.config.max_retries:
                        time.sleep(self._calc_delay(attempt))
                    continue

                # 成功 → 重置 429 计数器
                if self._consecutive_429 > 0:
                    self._consecutive_429 = 0
                    self._429_amplifier = max(self._429_amplifier * 0.8, 1.0)

                return resp

            except self.config.retry_on_exceptions as e:
                last_exception = e
                logger.warning(
                    "[%s] %s (attempt %d/%d)",
                    source_name, type(e).__name__, attempt + 1,
                    self.config.max_retries,
                )
                if attempt < self.config.max_retries:
                    time.sleep(self._calc_delay(attempt))

        if last_exception:
            logger.error("[%s] 所有重试已用尽: %s", source_name, last_exception)
        return None

    def _calc_delay(self, attempt: int) -> float:
        delay = self.config.base_delay * (self.config.backoff_factor ** attempt)
        delay = min(delay, self.config.max_delay)
        if self.config.jitter:
            delay *= random.uniform(0.75, 1.25)
        return delay

    @staticmethod
    def _parse_retry_after(response: requests.Response) -> float:
        header = response.headers.get("Retry-After", "")
        if not header:
            return -1.0
        try:
            return float(header)
        except ValueError:
            return -1.0

    def reset(self) -> None:
        self._consecutive_429 = 0
        self._429_amplifier = 1.0