"""Crossref 适配器"""
from __future__ import annotations

import logging
from typing import Optional

from .base import BaseSource
from ..core.models import Paper, PaperSource

logger = logging.getLogger(__name__)

CROSSREF_API = "https://api.crossref.org/works"


class CrossrefAdapter(BaseSource):
    source = PaperSource.CROSSREF

    @property
    def name(self) -> str:
        return "crossref"

    def search(
        self,
        query: str,
        max_results: int = 200,
        year_from: Optional[int] = None,
        year_to: Optional[int] = None,
    ) -> list[Paper]:
        papers: list[Paper] = []
        rows_per_page = 100
        cursor = "*"

        while len(papers) < max_results:
            params: dict = {
                "query": query,
                "rows": min(rows_per_page, max_results - len(papers)),
                "cursor": cursor,
                "mailto": self.contact_email,
                "sort": "relevance",
            }
            if year_from:
                params["filter"] = f"from-pub-date:{year_from}-01-01,until-pub-date:{year_to or '9999'}-12-31"

            resp = self._make_request(CROSSREF_API, params)
            if resp is None or resp.status_code != 200:
                logger.warning("[crossref] 请求失败，cursor=%s", cursor)
                break

            data = resp.json()
            message = data.get("message", {})
            items = message.get("items", [])

            batch = [self._parse_item(wi) for wi in items]
            papers.extend([p for p in batch if p is not None])

            cursor = message.get("next-cursor", "")
            if not cursor or len(items) == 0:
                break

        logger.info("[crossref] 完成: %d papers", len(papers))
        return papers[:max_results]

    def _parse_item(self, item: dict) -> Optional[Paper]:
        try:
            title_list = item.get("title", [])
            title = title_list[0] if title_list else ""
            if not title:
                return None

            authors: list[str] = []
            for a in item.get("author", []) or []:
                family = a.get("family", "")
                given = a.get("given", "")
                name = f"{given} {family}".strip()
                if name:
                    authors.append(name)

            # Year
            year = None
            pub_parts = item.get("published-print") or item.get("published-online") or {}
            date_parts = pub_parts.get("date-parts", [[None]])[0]
            if date_parts and date_parts[0]:
                year = date_parts[0]

            doi = item.get("DOI")

            journal = None
            container = item.get("container-title", [])
            if container:
                journal = container[0]

            abstract = item.get("abstract", "")

            # PDF 链接
            pdf_url = None
            for link in item.get("link", []) or []:
                if link.get("content-type") in ("application/pdf", "text/xml"):
                    pdf_url = link.get("URL")
                    break

            return Paper(
                title=title,
                authors=authors,
                year=year,
                journal=journal,
                doi=doi,
                abstract=abstract,
                source=PaperSource.CROSSREF,
                pdf_url=pdf_url,
                source_url=f"https://doi.org/{doi}" if doi else None,
            )
        except Exception:
            logger.exception("[crossref] 解析条目异常")
            return None

    def fetch_pdf_url(self, paper: Paper) -> Optional[str]:
        return paper.pdf_url