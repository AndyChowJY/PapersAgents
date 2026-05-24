"""arXiv 适配器 — 搜索 + PDF 直链"""
from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Optional
from urllib.parse import urlencode

from .base import BaseSource
from ..core.models import Paper, PaperSource

logger = logging.getLogger(__name__)

ARXIV_API_URL = "https://export.arxiv.org/api/query"
ARXIV_NS = {"atom": "http://www.w3.org/2005/Atom"}


class ArxivAdapter(BaseSource):
    source = PaperSource.ARXIV

    @property
    def name(self) -> str:
        return "arxiv"

    def search(
        self,
        query: str,
        max_results: int = 200,
        year_from: Optional[int] = None,
        year_to: Optional[int] = None,
    ) -> list[Paper]:
        search_query = query
        if year_from:
            search_query = f"({search_query}) AND submittedDate:[{year_from}0000 TO {year_to or datetime.now().year}1231]"

        params = {
            "search_query": search_query,
            "start": 0,
            "max_results": min(max_results, 100),
            "sortBy": "submittedDate",
            "sortOrder": "descending",
        }

        papers: list[Paper] = []
        retrieved = 0

        while retrieved < max_results:
            params["start"] = retrieved
            params["max_results"] = min(max_results - retrieved, 100)

            resp = self._make_request(ARXIV_API_URL, params)
            if resp is None or resp.status_code != 200:
                logger.warning("[arxiv] 请求失败，已获取 %d 篇", retrieved)
                break

            entries = self._parse_response(resp.text)
            if not entries:
                break

            papers.extend(entries)
            retrieved += len(entries)
            logger.info("[arxiv] 已获取 %d/%d", retrieved, max_results)

        return papers

    def _parse_response(self, xml_text: str) -> list[Paper]:
        papers: list[Paper] = []
        try:
            root = ET.fromstring(xml_text)
            for entry in root.findall("atom:entry", ARXIV_NS):
                paper = self._parse_entry(entry)
                if paper:
                    papers.append(paper)
        except ET.ParseError as e:
            logger.error("[arxiv] XML 解析失败: %s", e)
        return papers

    def _parse_entry(self, entry: ET.Element) -> Optional[Paper]:
        try:
            title_el = entry.find("atom:title", ARXIV_NS)
            title = title_el.text.strip() if title_el is not None and title_el.text else ""
            if not title:
                return None

            arxiv_id = ""
            id_el = entry.find("atom:id", ARXIV_NS)
            if id_el is not None and id_el.text:
                arxiv_id = id_el.text.split("/abs/")[-1]

            authors: list[str] = []
            for author in entry.findall("atom:author", ARXIV_NS):
                name_el = author.find("atom:name", ARXIV_NS)
                if name_el is not None and name_el.text:
                    authors.append(name_el.text.strip())

            year = None
            pub_el = entry.find("atom:published", ARXIV_NS)
            if pub_el is not None and pub_el.text:
                try:
                    year = int(pub_el.text[:4])
                except ValueError:
                    pass

            abstract = ""
            abs_el = entry.find("atom:summary", ARXIV_NS)
            if abs_el is not None and abs_el.text:
                abstract = abs_el.text.strip()

            # arXiv PDF 链接
            pdf_url = f"https://arxiv.org/pdf/{arxiv_id}"

            return Paper(
                title=title,
                authors=authors,
                year=year,
                journal=None,
                arxiv_id=arxiv_id,
                doi=None,
                abstract=abstract,
                source=PaperSource.ARXIV,
                is_oa=True,
                pdf_url=pdf_url,
                source_url=f"https://arxiv.org/abs/{arxiv_id}",
            )
        except Exception:
            logger.exception("[arxiv] 解析条目异常")
            return None

    def fetch_pdf_url(self, paper: Paper) -> Optional[str]:
        if paper.arxiv_id:
            return f"https://arxiv.org/pdf/{paper.arxiv_id}"
        return None