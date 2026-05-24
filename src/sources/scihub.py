"""Sci-Hub 适配器 — 多镜像自动切换 + DOI 直接下载"""
from __future__ import annotations

import logging
import re
import time
from typing import Optional

import requests
from bs4 import BeautifulSoup

from .base import BaseSource
from ..core.models import Paper, PaperSource

logger = logging.getLogger(__name__)

# Sci-Hub 镜像列表（2026-05 浏览器验证可用）
DEFAULT_MIRRORS = [
    "https://sci-hub.mobi",
    "https://www.sci-hub.shop",
    "https://www.sci-hub.ee",
    "https://www.sci-hub.vg",
    "https://www.sci-hub.mk",
]

# Sci-Hub 已知域名变动频繁，可通过环境变量 SCIHUB_MIRRORS 覆盖
# 格式: SCIHUB_MIRRORS=https://sci-hub.se,https://sci-hub.ru,https://sci-hub.st


class SciHubAdapter(BaseSource):
    """Sci-Hub 适配器 — 通过 DOI 直接获取 PDF，不提供搜索功能

    注意: Sci-Hub 主要覆盖 2023 年之前的文献，最新论文覆盖率有限。
    在某些地区/机构使用 Sci-Hub 可能涉及版权法律风险，请了解所在机构的相关政策。
    """
    source = PaperSource.SCIHUB

    def __init__(self, mirrors: list[str] | None = None, verify_ssl: bool = True, **kwargs):
        super().__init__(**kwargs)
        self.mirrors = mirrors or DEFAULT_MIRRORS
        self.verify_ssl = verify_ssl
        self._working_mirror: Optional[str] = None
        self._mirror_last_check: float = 0.0
        self._mirror_check_interval: float = 300.0  # 5分钟缓存

    @property
    def name(self) -> str:
        return "scihub"

    def search(self, query: str, max_results: int = 200, **kwargs) -> list[Paper]:
        raise NotImplementedError("Sci-Hub 不支持关键词搜索，请使用 fetch_pdf_url() 按 DOI 获取 PDF")

    def fetch_pdf_url(self, paper: Paper) -> Optional[str]:
        """通过 Sci-Hub 获取论文 PDF 链接"""
        doi = paper.doi
        if not doi:
            logger.debug("[scihub] 论文无 DOI，跳过")
            return None

        # 检查年份：Sci-Hub 主要覆盖 2023 年前文献
        if paper.year and paper.year > 2023:
            logger.debug("[scihub] 论文年份 %d > 2023，覆盖率低但仍尝试", paper.year)

        mirror = self._get_working_mirror()
        if not mirror:
            logger.error("[scihub] 无可用镜像")
            return None

        try:
            url = f"{mirror}/{doi}"
            resp = self.session.get(url, timeout=self.timeout, allow_redirects=True)

            if resp.status_code == 200:
                # 解析页面，提取 PDF 链接
                pdf_url = self._extract_pdf_url(resp.text, doi)
                if pdf_url:
                    logger.info("[scihub] 提取到 PDF 链接: %s", pdf_url[:100])
                    return pdf_url
                else:
                    logger.warning("[scihub] 页面解析未找到 PDF 链接: %s", doi)
            elif resp.status_code == 404:
                logger.debug("[scihub] 论文未收录: %s", doi)
            elif resp.status_code == 403:
                logger.warning("[scihub] 镜像被屏蔽 %s: %s", mirror, doi)
                # 标记当前镜像不可用，下次重新检测
                self._working_mirror = None
            else:
                logger.warning("[scihub] HTTP %d: %s", resp.status_code, doi)

        except requests.RequestException as e:
            logger.warning("[scihub] 请求异常 %s: %s", e, doi)
            self._working_mirror = None  # 标记不可用

        return None

    def _extract_pdf_url(self, html: str, doi: str) -> Optional[str]:
        """从 Sci-Hub 页面提取 PDF 直接下载链接"""
        try:
            soup = BeautifulSoup(html, "html.parser")

            # 方法1: 查找 <iframe> 中的 PDF 链接
            iframe = soup.find("iframe", id="pdf")
            if iframe and iframe.get("src"):
                src = iframe["src"]
                if src.startswith("//"):
                    src = "https:" + src
                if src.endswith(".pdf") or "pdf" in src.lower():
                    return src

            # 方法2: 查找 <embed> 标签
            embed = soup.find("embed", type="application/pdf")
            if embed and embed.get("src"):
                src = embed["src"]
                if src.startswith("//"):
                    src = "https:" + src
                return src

            # 方法3: 查找页面中的 PDF 链接按钮
            for a in soup.find_all("a"):
                href = a.get("href", "")
                text = a.get_text(strip=True).lower()
                if "save" in text or "download" in text or href.endswith(".pdf"):
                    if href.startswith("//"):
                        href = "https:" + href
                    return href

            # 方法4: 正则匹配所有 PDF URL
            pdf_patterns = [
                r'(https?://[^\s"\']+\.pdf)',
                r'src="(//[^\s"\']+\.pdf)"',
                r"location\.href\s*=\s*['\"]([^'\"]+\.pdf)['\"]",
            ]
            for pattern in pdf_patterns:
                matches = re.findall(pattern, html, re.IGNORECASE)
                for match in matches:
                    url = match if match.startswith("http") else f"https:{match}"
                    if not any(skip in url.lower() for skip in ["google", "facebook", "twitter", "schema.org"]):
                        return url

        except Exception as e:
            logger.error("[scihub] HTML 解析异常: %s", e)

        return None

    def _get_working_mirror(self) -> Optional[str]:
        """获取/检测可用的 Sci-Hub 镜像（带缓存）"""
        now = time.monotonic()
        if self._working_mirror and (now - self._mirror_last_check) < self._mirror_check_interval:
            return self._working_mirror

        for mirror in self.mirrors:
            try:
                resp = self.session.get(mirror, timeout=10, allow_redirects=True)
                if resp.status_code == 200 and "sci-hub" in resp.text.lower():
                    self._working_mirror = mirror
                    self._mirror_last_check = now
                    logger.info("[scihub] 镜像可用: %s", mirror)
                    return mirror
            except requests.RequestException:
                logger.debug("[scihub] 镜像不可达: %s", mirror)
                continue

        logger.warning("[scihub] 所有镜像均不可用")
        return None

    def is_available(self) -> bool:
        return self._get_working_mirror() is not None

    def refresh_mirrors(self, mirrors: list[str]) -> None:
        """手动更新镜像列表"""
        self.mirrors = mirrors
        self._working_mirror = None
        self._mirror_last_check = 0.0