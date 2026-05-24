"""Unpaywall 适配器 — OA PDF 查询"""
from __future__ import annotations

import logging
from typing import Optional

from .base import BaseSource
from ..core.models import Paper, PaperSource

logger = logging.getLogger(__name__)

UNPAYWALL_API = "https://api.unpaywall.org/v2"


class UnpaywallAdapter(BaseSource):
    """Unpaywall — 仅用于 PDF 查询，不做搜索"""
    source = PaperSource.UNPAYWALL

    @property
    def name(self) -> str:
        return "unpaywall"

    def search(self, query: str, max_results: int = 200, **kwargs) -> list[Paper]:
        raise NotImplementedError("Unpaywall 不支持 keyword 搜索，使用 lookup() 按 DOI 查询")

    def lookup(self, doi: str) -> Optional[dict]:
        """按 DOI 查询 OA 状态"""
        params = {"doi": doi, "email": self.contact_email}
        resp = self._make_request(UNPAYWALL_API, params)
        if resp is None or resp.status_code != 200:
            logger.warning("[unpaywall] lookup 失败: %s", doi)
            return None
        return resp.json()

    def fetch_pdf_url(self, paper: Paper) -> Optional[str]:
        if not paper.doi:
            return None

        data = self.lookup(paper.doi)
        if data is None:
            return None

        best_location = data.get("best_oa_location") or {}
        if best_location:
            pdf_url = best_location.get("url_for_pdf")
            if pdf_url:
                return pdf_url

            # fallback: url_for_landing_page
            landing = best_location.get("url_for_landing_page")
            if landing:
                return landing

        return None

    def is_oa(self, doi: str) -> bool:
        data = self.lookup(doi)
        return data.get("is_oa", False) if data else False