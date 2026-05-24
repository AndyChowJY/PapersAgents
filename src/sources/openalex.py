"""OpenAlex 适配器 — cursor-based 分页"""
from __future__ import annotations

import logging
from typing import Optional

from .base import BaseSource
from ..core.models import Paper, PaperSource

logger = logging.getLogger(__name__)

OPENALEX_API = "https://api.openalex.org/works"


class OpenAlexAdapter(BaseSource):
    source = PaperSource.OPENALEX

    @property
    def name(self) -> str:
        return "openalex"

    def search(
        self,
        query: str,
        max_results: int = 200,
        year_from: Optional[int] = None,
        year_to: Optional[int] = None,
    ) -> list[Paper]:
        params: dict = {
            "search": query,
            "per_page": min(max_results, 200),
            "sort": "cited_by_count:desc",
            "mailto": self.contact_email,
        }
        if year_from:
            params["filter"] = f"publication_year:{year_from}-{year_to or '9999'}"

        papers: list[Paper] = []
        next_cursor: str = "*"

        while len(papers) < max_results and next_cursor:
            params["cursor"] = next_cursor
            params["per_page"] = min(max_results - len(papers), 200)

            resp = self._make_request(OPENALEX_API, params)
            if resp is None or resp.status_code != 200:
                logger.warning("[openalex] 请求失败，已获取 %d", len(papers))
                break

            data = resp.json()
            batch = [self._parse_work(w) for w in data.get("results", []) if isinstance(w, dict)]
            papers.extend([p for p in batch if p is not None])

            next_cursor = data.get("meta", {}).get("next_cursor")
            logger.info("[openalex] cursor=%s..., 已获取 %d/%d", str(next_cursor)[:20] if next_cursor else "None", len(papers), max_results)

        logger.info("[openalex] 完成: %d papers", len(papers))
        return papers[:max_results]

    def _parse_work(self, work: dict) -> Optional[Paper]:
        try:
            title = work.get("title", "")
            if not title:
                return None

            # Authors: authorship 数组 → 提取 author.display_name
            authors: list[str] = []
            for authorship in work.get("authorships", []) or []:
                author = authorship.get("author", {}) if isinstance(authorship, dict) else {}
                if author and author.get("display_name"):
                    authors.append(author["display_name"])

            year = work.get("publication_year")

            # Journal: primary_location.source.display_name
            journal = None
            primary = work.get("primary_location") or {}
            source = primary.get("source") or {}
            if source:
                journal = source.get("display_name") or source.get("abbreviated_title")

            doi = work.get("doi")
            if doi:
                doi = doi.replace("https://doi.org/", "")

            is_oa = work.get("open_access", {}).get("is_oa", False) if isinstance(work.get("open_access"), dict) else False
            oa_url = work.get("open_access", {}).get("oa_url") if isinstance(work.get("open_access"), dict) else None
            pdf_url = oa_url if is_oa else None

            return Paper(
                title=title,
                authors=authors,
                year=year,
                journal=journal,
                doi=doi,
                abstract=work.get("abstract_inverted_index"),  # 需要 reconstruct_inverted_index
                source=PaperSource.OPENALEX,
                is_oa=is_oa,
                pdf_url=pdf_url,
                citations=work.get("cited_by_count", 0) or 0,
                source_url=work.get("id"),
            )
        except Exception:
            logger.exception("[openalex] 解析 work 异常")
            return None

    def fetch_pdf_url(self, paper: Paper) -> Optional[str]:
        return paper.pdf_url


def reconstruct_abstract(inverted_index: dict | None) -> str:
    """从 OpenAlex inverted index 重建摘要文本"""
    if not inverted_index or not isinstance(inverted_index, dict):
        return ""
    positions: list[tuple[int, str]] = []
    for word, pos_list in inverted_index.items():
        for p in pos_list:
            positions.append((p, word))
    positions.sort(key=lambda x: x[0])
    return " ".join(w for _, w in positions)