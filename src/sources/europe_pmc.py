"""Europe PMC 适配器"""
from __future__ import annotations

import logging
from typing import Optional

from .base import BaseSource
from ..core.models import Paper, PaperSource

logger = logging.getLogger(__name__)

EPMC_API = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"


class EuropePMCAdapter(BaseSource):
    source = PaperSource.EUROPE_PMC

    @property
    def name(self) -> str:
        return "europe_pmc"

    def search(
        self,
        query: str,
        max_results: int = 200,
        year_from: Optional[int] = None,
        year_to: Optional[int] = None,
    ) -> list[Paper]:
        papers: list[Paper] = []
        page_size = min(max_results, 100)
        cursor = "*"

        while len(papers) < max_results:
            params: dict = {
                "query": query,
                "resultType": "core",
                "pageSize": page_size,
                "cursorMark": cursor,
                "format": "json",
                "sort": "RELEVANCE",
            }
            if year_from:
                params["query"] = f"({query}) AND (FIRST_PDATE:[{year_from}-01-01 TO {year_to or '9999'}-12-31])"

            resp = self._make_request(EPMC_API, params)
            if resp is None or resp.status_code != 200:
                logger.warning("[europe_pmc] 请求失败 cursor=%s", cursor)
                break

            data = resp.json()
            result_list = data.get("resultList", {})
            results = result_list.get("result", [])

            batch = [self._parse_result(r) for r in results]
            papers.extend([p for p in batch if p is not None])

            next_cursor = result_list.get("nextCursorMark", "")
            if not next_cursor or next_cursor == cursor or len(results) == 0:
                break
            cursor = next_cursor

        logger.info("[europe_pmc] 完成: %d papers", len(papers))
        return papers[:max_results]

    def _parse_result(self, r: dict) -> Optional[Paper]:
        try:
            title = r.get("title", "")
            if not title:
                return None

            authors = r.get("authorString", "")
            author_list = [a.strip() for a in authors.split(",") if a.strip()]

            year = None
            pub_year = r.get("pubYear", "")
            if pub_year:
                try:
                    year = int(pub_year)
                except ValueError:
                    pass

            doi = r.get("doi")
            pmid = r.get("pmid")
            pmcid = r.get("pmcid")

            is_oa = r.get("isOpenAccess") == "Y"

            # PDF 链接
            pdf_url = None
            full_text_urls = r.get("fullTextUrlList", {})
            if full_text_urls:
                for ftu in full_text_urls.get("fullTextUrl", []) or []:
                    if ftu.get("availability") == "Open access":
                        pdf_url = ftu.get("url")
                        break

            return Paper(
                title=title,
                authors=author_list,
                year=year,
                journal=r.get("journalTitle"),
                doi=doi,
                pmid=pmid,
                pmcid=pmcid,
                abstract=r.get("abstractText", ""),
                source=PaperSource.EUROPE_PMC,
                is_oa=is_oa,
                pdf_url=pdf_url,
                citations=r.get("citedByCount", 0) or 0,
            )
        except Exception:
            logger.exception("[europe_pmc] 解析条目异常")
            return None

    def fetch_pdf_url(self, paper: Paper) -> Optional[str]:
        if paper.pmcid:
            return f"https://www.ncbi.nlm.nih.gov/pmc/articles/{paper.pmcid}/pdf/"
        return paper.pdf_url