"""PubMed / NCBI E-utilities 适配器"""
from __future__ import annotations

import logging
import time
import xml.etree.ElementTree as ET
from typing import Optional
from urllib.parse import urlencode

from .base import BaseSource
from ..core.models import Paper, PaperSource

logger = logging.getLogger(__name__)

PUBMED_BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
PUBMED_SEARCH = f"{PUBMED_BASE}/esearch.fcgi"
PUBMED_FETCH = f"{PUBMED_BASE}/efetch.fcgi"
PUBMED_SUMMARY = f"{PUBMED_BASE}/esummary.fcgi"


class PubMedAdapter(BaseSource):
    source = PaperSource.PUBMED

    @property
    def name(self) -> str:
        return "pubmed"

    def search(
        self,
        query: str,
        max_results: int = 200,
        year_from: Optional[int] = None,
        year_to: Optional[int] = None,
    ) -> list[Paper]:
        date_filter = ""
        if year_from:
            date_filter = f" AND (\"{year_from}\"[Date - Publication] : \"{year_to or '3000'}\"[Date - Publication])"

        search_query = f"{query}{date_filter}"
        base_params = {
            "db": "pubmed",
            "retmode": "json",
            "sort": "relevance",
        }
        if self.api_key:
            base_params["api_key"] = self.api_key

        # Step 1: ESearch 获取 PMID 列表
        esearch_params = {
            **base_params,
            "term": search_query,
            "retmax": max_results,
        }
        resp = self._make_request(PUBMED_SEARCH, esearch_params)
        if resp is None or resp.status_code != 200:
            logger.error("[pubmed] ESearch 请求失败")
            return []

        esearch_data = resp.json()
        id_list = esearch_data.get("esearchresult", {}).get("idlist", [])
        if not id_list:
            return []

        logger.info("[pubmed] ESearch: %d PMIDs found", len(id_list))

        # Step 2: EFetch 批量获取详细数据 (XML)
        papers: list[Paper] = []
        batch_size = 100

        for i in range(0, len(id_list), batch_size):
            batch = id_list[i: i + batch_size]
            efetch_params = {
                "db": "pubmed",
                "retmode": "xml",
                "id": ",".join(batch),
            }
            if self.api_key:
                efetch_params["api_key"] = self.api_key

            resp = self._make_request(PUBMED_FETCH, efetch_params)
            if resp is None or resp.status_code != 200:
                logger.warning("[pubmed] EFetch batch %d 失败", i // batch_size)
                continue

            batch_papers = self._parse_efetch_xml(resp.text)
            papers.extend(batch_papers)
            time.sleep(0.35)  # NCBI 限流: 无 Key 3/s, 有 Key 10/s

        logger.info("[pubmed] 解析完成: %d papers", len(papers))
        return papers[:max_results]

    def _parse_efetch_xml(self, xml_text: str) -> list[Paper]:
        papers: list[Paper] = []
        try:
            root = ET.fromstring(xml_text)
            for article in root.findall(".//PubmedArticle"):
                paper = self._parse_article(article)
                if paper:
                    papers.append(paper)
        except ET.ParseError as e:
            logger.error("[pubmed] XML 解析失败: %s", e)
        return papers

    def _parse_article(self, article: ET.Element) -> Optional[Paper]:
        try:
            medline = article.find(".//MedlineCitation")
            if medline is None:
                return None

            # Title
            title_el = medline.find(".//ArticleTitle")
            title = "".join(title_el.itertext()) if title_el is not None else ""
            if not title:
                return None

            # PMID
            pmid_el = medline.find(".//PMID")
            pmid = pmid_el.text if pmid_el is not None else None

            # PMCID
            pmcid = None
            for other_id in medline.findall(".//OtherID[@Source='PMC']"):
                pmcid = other_id.text
                break

            # DOI
            doi = None
            for eid in article.findall(".//ELocationID[@EIdType='doi']"):
                doi = eid.text
            if doi is None:
                for aid in article.findall(".//ArticleId[@IdType='doi']"):
                    doi = aid.text

            # Authors
            authors: list[str] = []
            for author in medline.findall(".//Author"):
                last = author.find("./LastName")
                fore = author.find("./ForeName")
                if last is not None and last.text:
                    name = last.text
                    if fore is not None and fore.text:
                        name = f"{fore.text} {name}"
                    authors.append(name)

            # Year
            year = None
            pub_date = medline.find(".//PubDate")
            if pub_date is not None:
                year_el = pub_date.find("./Year")
                if year_el is not None and year_el.text:
                    try:
                        year = int(year_el.text)
                    except ValueError:
                        pass

            # Journal
            journal = None
            journal_el = medline.find(".//Journal/Title")
            if journal_el is not None and journal_el.text:
                journal = journal_el.text.strip()

            # Abstract
            abstract = ""
            abs_el = medline.find(".//Abstract")
            if abs_el is not None:
                parts = []
                for at in abs_el.findall(".//AbstractText"):
                    label = at.get("Label", "")
                    text = "".join(at.itertext()) if at.text else ""
                    parts.append(f"{label}: {text}" if label else text)
                abstract = "\n".join(parts)

            return Paper(
                title=title,
                authors=authors,
                year=year,
                journal=journal,
                doi=doi,
                pmid=pmid,
                pmcid=pmcid,
                abstract=abstract,
                source=PaperSource.PUBMED,
                source_url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
            )
        except Exception:
            logger.exception("[pubmed] 解析条目异常")
            return None

    def fetch_pdf_url(self, paper: Paper) -> Optional[str]:
        if paper.pmcid:
            return f"https://www.ncbi.nlm.nih.gov/pmc/articles/{paper.pmcid}/pdf/"
        return None