"""Semantic Scholar 适配器 — Bulk Search (token 分页) + Relevance Search (offset 分页)"""
from __future__ import annotations

import logging
from typing import Optional

from .base import BaseSource
from ..core.models import Paper, PaperSource

logger = logging.getLogger(__name__)

S2_SEARCH_URL = "https://api.semanticscholar.org/graph/v1/paper/search"
S2_BULK_URL = "https://api.semanticscholar.org/graph/v1/paper/search/bulk"
S2_PAPER_FIELDS = (
    "title,authors,year,journal,externalIds,abstract,url,"
    "isOpenAccess,openAccessPdf,publicationTypes,citationCount"
)


class SemanticScholarAdapter(BaseSource):
    source = PaperSource.SEMANTIC_SCHOLAR

    def __init__(self, prefer_bulk: bool = True, **kwargs):
        super().__init__(**kwargs)
        self.prefer_bulk = prefer_bulk

    @property
    def name(self) -> str:
        return "semantic_scholar"

    def search(
        self,
        query: str,
        max_results: int = 200,
        year_from: Optional[int] = None,
        year_to: Optional[int] = None,
    ) -> list[Paper]:
        if self.api_key and self.prefer_bulk:
            return self._search_bulk(query, max_results, year_from, year_to)
        return self._search_relevance(query, max_results, year_from, year_to)

    def _search_bulk(
        self,
        query: str,
        max_results: int = 200,
        year_from: Optional[int] = None,
        year_to: Optional[int] = None,
    ) -> list[Paper]:
        """Bulk Search — token-based 分页，最稳定高效"""
        params: dict = {
            "q": query,
            "limit": min(max_results, 1000),
            "fields": S2_PAPER_FIELDS,
            "sort": "publicationDate:desc",
        }
        if year_from:
            params["year"] = f"{year_from}-{year_to or ''}"

        headers = {"x-api-key": self.api_key} if self.api_key else None
        papers: list[Paper] = []
        token: Optional[str] = None

        while len(papers) < max_results:
            if token:
                params["token"] = token

            resp = self._make_request(S2_BULK_URL, params, headers=headers)
            if resp is None or resp.status_code != 200:
                logger.warning("[s2] Bulk search 请求失败")
                break

            data = resp.json()
            batch = [self._parse_paper(p) for p in data.get("data", [])]
            papers.extend([p for p in batch if p is not None])

            token = data.get("token")
            if not token:
                break

        logger.info("[s2] Bulk search: %d papers total", len(papers))
        return papers[:max_results]

    def _search_relevance(
        self,
        query: str,
        max_results: int = 200,
        year_from: Optional[int] = None,
        year_to: Optional[int] = None,
    ) -> list[Paper]:
        """Relevance Search — offset 分页（无 API Key 时使用）"""
        params: dict = {
            "query": query,
            "limit": min(max_results, 100),
            "fields": S2_PAPER_FIELDS,
        }
        if year_from:
            params["year"] = f"{year_from}-{year_to or ''}"

        papers: list[Paper] = []
        offset = 0

        while offset < min(max_results, 10000):
            params["offset"] = offset

            resp = self._make_request(S2_SEARCH_URL, params)
            if resp is None or resp.status_code != 200:
                logger.warning("[s2] Relevance search 请求失败")
                break

            data = resp.json()
            batch = [self._parse_paper(p) for p in data.get("data", []) if isinstance(p, dict)]
            papers.extend([p for p in batch if p is not None])

            if len(batch) < params["limit"]:
                break
            offset += len(batch)

        logger.info("[s2] Relevance search: %d papers total", len(papers))
        return papers[:max_results]

    def _parse_paper(self, data: dict) -> Optional[Paper]:
        try:
            title = data.get("title", "")
            if not title:
                return None

            authors = [a.get("name", "") for a in data.get("authors", [])]
            year = data.get("year")
            journal = (data.get("journal") or {}).get("name") if isinstance(data.get("journal"), dict) else None

            externals = data.get("externalIds", {}) or {}
            doi = externals.get("DOI")
            arxiv_id = externals.get("ArXiv")

            is_oa = data.get("isOpenAccess", False)
            oa_info = data.get("openAccessPdf") or {}
            pdf_url = oa_info.get("url")

            return Paper(
                title=title,
                authors=authors,
                year=year,
                journal=journal,
                doi=doi,
                arxiv_id=arxiv_id,
                abstract=data.get("abstract", ""),
                source=PaperSource.SEMANTIC_SCHOLAR,
                is_oa=is_oa,
                pdf_url=pdf_url,
                citations=data.get("citationCount", 0) or 0,
                source_url=data.get("url"),
            )
        except Exception:
            logger.exception("[s2] 解析论文数据异常")
            return None

    def fetch_pdf_url(self, paper: Paper) -> Optional[str]:
        return paper.pdf_url