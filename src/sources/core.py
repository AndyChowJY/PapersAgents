"""CORE API v3 适配器 — 含日配额追踪"""
from __future__ import annotations

import logging
from typing import Optional

from .base import BaseSource
from ..core.models import Paper, PaperSource

logger = logging.getLogger(__name__)

CORE_API = "https://api.core.ac.uk/v3/search/works"


class COREAdapter(BaseSource):
    source = PaperSource.CORE

    def __init__(self, daily_quota: int = 1000, **kwargs):
        super().__init__(**kwargs)
        self.daily_quota = daily_quota
        self._used_today = 0

    @property
    def name(self) -> str:
        return "core"

    def search(
        self,
        query: str,
        max_results: int = 200,
        year_from: Optional[int] = None,
        year_to: Optional[int] = None,
    ) -> list[Paper]:
        if self._used_today >= self.daily_quota:
            logger.warning("[core] 日配额已耗尽 (%d/%d)，跳过搜索", self._used_today, self.daily_quota)
            return []

        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else None
        papers: list[Paper] = []
        offset = 0
        limit = min(max_results, 100)

        while len(papers) < max_results:
            if self._used_today + 1 > self.daily_quota:
                logger.warning("[core] 接近日配额限制，停止 (%d/%d)", self._used_today, self.daily_quota)
                break

            params: dict = {
                "q": query,
                "limit": limit,
                "offset": offset,
                "scroll": False,
            }
            if year_from:
                params["q"] = f"({query}) AND yearPublished>={year_from}" + (
                    f" AND yearPublished<={year_to}" if year_to else ""
                )

            resp = self._make_request(CORE_API, params, headers=headers)
            self._used_today += 1

            # 同步服务端配额
            limit_header = resp.headers.get("X-RateLimit-Limit") if resp else None
            remaining_header = resp.headers.get("X-RateLimit-Remaining") if resp else None
            if remaining_header:
                try:
                    remaining = int(remaining_header)
                    logger.debug("[core] 剩余配额: %s/%s", remaining, limit_header or "?")
                except ValueError:
                    pass

            if resp is None or resp.status_code != 200:
                logger.warning("[core] 请求失败 offset=%d", offset)
                break

            data = resp.json()
            results = data.get("results", [])

            batch = [self._parse_work(w) for w in results]
            papers.extend([p for p in batch if p is not None])

            if len(results) < limit:
                break
            offset += limit

        logger.info("[core] 完成: %d papers (quota used: %d/%d)", len(papers), self._used_today, self.daily_quota)
        return papers[:max_results]

    def _parse_work(self, work: dict) -> Optional[Paper]:
        try:
            title = work.get("title", "")
            if not title:
                return None

            authors = []
            for a in work.get("authors", []) or []:
                name = a.get("name", "") if isinstance(a, dict) else str(a)
                if name:
                    authors.append(name)

            year = work.get("yearPublished")

            doi = work.get("doi")
            if doi:
                doi = doi.replace("https://doi.org/", "")

            # PDF download URL
            pdf_url = work.get("downloadUrl")

            return Paper(
                title=title,
                authors=authors,
                year=year,
                journal=work.get("journal"),
                doi=doi,
                abstract=work.get("abstract", ""),
                source=PaperSource.CORE,
                is_oa=True,
                pdf_url=pdf_url,
                source_url=work.get("sourceUrl"),
            )
        except Exception:
            logger.exception("[core] 解析 work 异常")
            return None

    def fetch_pdf_url(self, paper: Paper) -> Optional[str]:
        return paper.pdf_url