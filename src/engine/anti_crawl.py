"""反爬工具箱 — UA 池、Accept-Language 轮换、高斯延迟、请求指纹随机化"""
from __future__ import annotations

import random
import time
from typing import Optional


class AntiCrawlKit:
    """统一反爬工具集"""

    USER_AGENTS = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 Edg/124.0.0.0",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15",
        "Mozilla/5.0 (X11; Linux x86_64; rv:126.0) Gecko/20100101 Firefox/126.0",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:126.0) Gecko/20100101 Firefox/126.0",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 14.5) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    ]

    ACCEPT_LANGUAGES = [
        "en-US,en;q=0.9",
        "en-GB,en;q=0.8,en-US;q=0.6",
        "en;q=0.9,zh-CN;q=0.8,zh;q=0.7",
        "en-US,en;q=0.9,fr;q=0.8",
    ]

    SEC_CH_UA = [
        '"Chromium";v="125", "Not.A/Brand";v="24"',
        '"Microsoft Edge";v="124", "Chromium";v="124", "Not.A/Brand";v="99"',
        '"Google Chrome";v="125", "Chromium";v="125", "Not.A/Brand";v="99"',
    ]

    SEC_CH_PLATFORM = ['"Windows"', '"macOS"', '"Linux"']

    def __init__(self, seed: int | None = None):
        self._rng = random.Random(seed)

    def random_ua(self) -> str:
        return self._rng.choice(self.USER_AGENTS)

    def random_accept_language(self) -> str:
        return self._rng.choice(self.ACCEPT_LANGUAGES)

    def random_headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        """生成包含 Sec-* 指纹头的完整请求头"""
        headers = {
            "User-Agent": self.random_ua(),
            "Accept-Language": self.random_accept_language(),
            "Sec-Ch-Ua": self._rng.choice(self.SEC_CH_UA),
            "Sec-Ch-Ua-Platform": self._rng.choice(self.SEC_CH_PLATFORM),
            "Sec-Ch-Ua-Mobile": "?0",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Dest": "document",
        }
        if extra:
            headers.update(extra)
        return headers

    def gaussian_delay(
        self, mean: float = 1.0, sigma: float = 0.3, min_delay: float = 0.1
    ) -> float:
        """高斯分布随机延迟"""
        delay = self._rng.gauss(mean, sigma)
        delay = max(min_delay, delay)
        return delay

    def sleep(self, mean: float = 1.0, sigma: float = 0.3) -> None:
        time.sleep(self.gaussian_delay(mean, sigma))

    def uniform_delay(self, min_sec: float = 0.5, max_sec: float = 2.0) -> float:
        return self._rng.uniform(min_sec, max_sec)