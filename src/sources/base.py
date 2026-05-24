"""数据源抽象基类 — 所有适配器的统一接口"""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Optional

import requests

from ..core.models import Paper, CrawlStats, PaperSource
from ..engine.anti_crawl import AntiCrawlKit
from ..engine.retry import RetryEngine, RetryConfig
from ..engine.rate_limiter import RateLimiter
from ..engine.session import create_session

logger = logging.getLogger(__name__)


class BaseSource(ABC):
    """数据源抽象基类，所有适配器继承此类"""

    source: PaperSource

    def __init__(
        self,
        contact_email: str = "",
        api_key: Optional[str] = None,
        proxy: Optional[str] = None,
        rate_limit: float = 1.0,
        max_retries: int = 3,
        min_interval: float = 1.0,
        timeout: int = 30,
        max_results_per_request: int = 100,
        anti_crawl: Optional[AntiCrawlKit] = None,
        retry_engine: Optional[RetryEngine] = None,
        rate_limiter: Optional[RateLimiter] = None,
    ):
        self.contact_email = contact_email
        self.api_key = api_key
        self.rate_limit = rate_limit
        self.max_retries = max_retries
        self.min_interval = min_interval
        self.timeout = timeout
        self.max_results_per_request = max_results_per_request

        self.session = create_session(
            proxy=proxy,
            contact_email=contact_email,
            timeout=timeout,
        )
        self.anti_crawl = anti_crawl or AntiCrawlKit()
        self.retry_engine = retry_engine or RetryEngine(
            RetryConfig(max_retries=max_retries)
        )
        self.rate_limiter = rate_limiter

    @abstractmethod
    def search(
        self,
        query: str,
        max_results: int = 200,
        year_from: Optional[int] = None,
        year_to: Optional[int] = None,
    ) -> list[Paper]:
        """搜索论文，返回标准化 Paper 列表"""
        ...

    @abstractmethod
    def fetch_pdf_url(self, paper: Paper) -> Optional[str]:
        """获取论文的 PDF 下载链接"""
        ...

    @property
    @abstractmethod
    def name(self) -> str:
        """数据源名称"""
        ...

    @property
    def enabled(self) -> bool:
        return True

    def close(self) -> None:
        """释放资源"""
        try:
            self.session.close()
        except Exception:
            pass

    def _make_request(self, url: str, params: dict, headers: dict | None = None) -> Optional[requests.Response]:
        """统一请求入口，集成限流、反爬、重试"""
        if self.rate_limiter:
            if not self.rate_limiter.wait(self.name):
                logger.error("[%s] 跳过请求：限流阻止", self.name)
                return None

        if headers is None:
            headers = self.anti_crawl.random_headers()

        def _do_request() -> requests.Response:
            return self.session.get(
                url, params=params, headers=headers, timeout=self.timeout
            )

        return self.retry_engine.execute(_do_request, source_name=self.name)

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(source={self.name})"