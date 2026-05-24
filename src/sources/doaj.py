"""DOAJ 适配器"""
from __future__ import annotations

import logging
from typing import Optional

from .base import BaseSource
from ..core.models import Paper, PaperSource

logger = logging.getLogger(__name__)

DOAJ_API = "https://doaj.org/api/search/articles"


class DOAJAdapter(BaseSource):
    source = PaperSource.DOAJ

    @property
    def name(self) -> str:
        return "doaj"

    def search(
        self,
        query: str,
        max_results: int = 200,
        year_from: Optional[int] = None,
        year_to: Optional[int] = None,
    ) -> list[Paper]:
        papers: list[Paper] = []
        page = 1
        page_size = min(max_results, 100)

        while len(papers) < max_results:
            params: dict = {
                "page": page,
                "pageSize": page_size,
                "q": query,
            }

            resp = self._make_request(DOAJ_API, params)
            if resp is None or resp.status_code != 200:
                logger.warning("[doaj] 请求失败 page=%d", page)
                break

            data = resp.json()
            results = data.get("results", [])

            batch = [self._parse_article(a) for a in results]
            papers.extend([p for p in batch if p is not None])

            if len(results) < page_size:
                break
            page += 1

        logger.info("[doaj] 完成: %d papers", len(papers))
        return papers[:max_results]

    def _parse_article(self, art: dict) -> Optional[Paper]:
        try:
            bib = art.get("bibjson", {})
            title = bib.get("title", "")
            if not title:
                return None

            authors = [a.get("name", "") for a in bib.get("author", []) if a.get("name")]
            year = bib.get("year")

            journal = bib.get("journal", {}).get("title") if isinstance(bib.get("journal"), dict) else None

            doi = None
            for ident in bib.get("identifier", []) or []:
                if ident.get("type") == "doi":
                    doi = ident.get("id")
                    break

            pdf_url = None
            for link in bib.get("link", []) or []:
                if link.get("type") == "fulltext":
                    pdf_url = link.get("url")
                    break

            return Paper(
                title=title,
                authors=authors,
                year=year,
                journal=journal,
                doi=doi,
                abstract=bib.get("abstract", ""),
                source=PaperSource.DOAJ,
                is_oa=True,
                pdf_url=pdf_url,
            )
        except Exception:
            logger.exception("[doaj] 解析条目异常")
            return None

    def fetch_pdf_url(self, paper: Paper) -> Optional[str]:
        return paper.pdf_url