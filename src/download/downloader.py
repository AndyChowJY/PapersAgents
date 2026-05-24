"""PDF 级联下载器 — 多源回退策略（含 Sci-Hub）"""
from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import Optional

import requests

from ..core.models import Paper, DownloadStatus, DownloadRecord
from ..core.history import DownloadHistory
from ..engine.anti_crawl import AntiCrawlKit
from ..sources.unpaywall import UnpaywallAdapter

logger = logging.getLogger(__name__)

HEADERS_PDF = {"Accept": "application/pdf,*/*"}


class CascadePDFDownloader:
    """级联 PDF 下载器: arXiv → OA direct → Unpaywall → PMC → CORE → Sci-Hub → landing page"""

    # 级联策略优先级
    CASCADE_ORDER = [
        "arxiv",           # arXiv 预印本直链
        "oa_direct",       # API 返回的 OA PDF 直链
        "s2_pdf",          # Semantic Scholar 的 openAccessPdf
        "unpaywall",       # Unpaywall OA 查询
        "pmc",             # PubMed Central
        "core_download",   # CORE API 下载链接
        "scihub",          # Sci-Hub DOI 下载
        "landing_page",    # 最后尝试通过 DOI landing page
    ]

    def __init__(
        self,
        output_dir: str | Path = "downloads",
        max_size_mb: int = 50,
        max_retries: int = 3,
        contact_email: str = "",
        history: Optional[DownloadHistory] = None,
        anti_crawl: Optional[AntiCrawlKit] = None,
        scihub_adapter=None,  # Optional[SciHubAdapter]
    ):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.max_size_bytes = max_size_mb * 1024 * 1024
        self.max_retries = max_retries
        self.contact_email = contact_email
        self.history = history
        self.anti_crawl = anti_crawl or AntiCrawlKit()
        self.scihub = scihub_adapter  # Sci-Hub 适配器实例

        self.session = requests.Session()
        self.session.headers.update(HEADERS_PDF)
        self.session.headers.update({"User-Agent": self.anti_crawl.random_ua()})

    def download(self, paper: Paper) -> Optional[Path]:
        """级联下载 PDF，返回保存路径"""
        dedup_key = paper.dedup_key

        # 1. 检查历史记录
        if self.history and self.history.was_successful(dedup_key):
            logger.debug("已下载过: %s", dedup_key)
            return None

        # 2. 尝试各级联策略
        for strategy in self.CASCADE_ORDER:
            url = self._get_url_for_strategy(paper, strategy)
            if not url:
                continue

            logger.info("[%s] 尝试策略 '%s': %s", dedup_key[:40], strategy, url[:100])
            result = self._try_download(url, paper)
            if result:
                self._record(paper, DownloadStatus.SUCCESS, str(result), strategy, url)
                return result

        # 全部失败
        logger.warning("所有策略均失败: %s", dedup_key)
        self._record(paper, DownloadStatus.FAILED, error_msg="all strategies failed")
        return None

    def _get_url_for_strategy(self, paper: Paper, strategy: str) -> Optional[str]:
        if strategy == "arxiv" and paper.arxiv_id:
            return f"https://arxiv.org/pdf/{paper.arxiv_id}"
        if strategy in ("oa_direct", "s2_pdf") and paper.pdf_url:
            return paper.pdf_url
        if strategy == "pmc" and paper.pmcid:
            return f"https://www.ncbi.nlm.nih.gov/pmc/articles/{paper.pmcid}/pdf/"
        if strategy == "core_download" and paper.pdf_url:
            return paper.pdf_url
        if strategy == "scihub" and paper.doi and self.scihub:
            return self.scihub.fetch_pdf_url(paper)
        if strategy == "landing_page":
            # 通过 DOI landing page
            if paper.doi:
                return f"https://doi.org/{paper.doi}"
            if paper.oa_url:
                return paper.oa_url
        return None

    def _try_download(self, url: str, paper: Paper) -> Optional[Path]:
        """尝试下载 PDF，含重试和预热请求"""
        for attempt in range(self.max_retries):
            try:
                # 预热请求 (HEAD 检查 Content-Type 和大小)
                head_resp = self.session.head(url, timeout=15, allow_redirects=True)
                content_type = head_resp.headers.get("Content-Type", "").lower()
                content_length = head_resp.headers.get("Content-Length")

                # VPN 拦截检测：Content-Type 为 text/html 但长度为 812 bytes (typical redirect page)
                if content_type.startswith("text/html") and content_length and int(content_length) < 2000:
                    logger.debug("疑似非 PDF 响应 (Content-Type=%s, Length=%s)", content_type, content_length)
                    if attempt < self.max_retries - 1:
                        continue

                if content_length and int(content_length) > self.max_size_bytes:
                    logger.info("文件过大 (%.1fMB > %dMB)", int(content_length) / 1024 / 1024, self.max_size_bytes // 1024 // 1024)
                    self._record(paper, DownloadStatus.SKIPPED, error_msg="file too large")
                    return None

                # 实际下载
                resp = self.session.get(url, timeout=60, allow_redirects=True, stream=True)
                if resp.status_code != 200:
                    logger.warning("下载失败 HTTP %d (attempt %d/%d)", resp.status_code, attempt + 1, self.max_retries)
                    if attempt < self.max_retries - 1:
                        time.sleep(2 * (attempt + 1))
                    continue

                # 流式写入 + PDF 头验证 + 大小限制
                filepath = self._save_stream(resp, paper)
                if filepath:
                    return filepath

            except requests.RequestException as e:
                logger.warning("下载异常 %s (attempt %d/%d)", e, attempt + 1, self.max_retries)
                if attempt < self.max_retries - 1:
                    time.sleep(2 * (attempt + 1))

        return None

    def _save_stream(self, resp: requests.Response, paper: Paper) -> Optional[Path]:
        """流式写入 PDF，验证文件头"""
        temp_path = self.output_dir / f".{paper.dedup_key.replace(':', '_')[:80]}.part"

        try:
            bytes_read = 0
            pdf_header_verified = False

            with open(temp_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=8192):
                    if chunk:
                        if not pdf_header_verified:
                            if not chunk.startswith(b"%PDF"):
                                logger.warning("非 PDF 文件头: %s", chunk[:20])
                                f.close()
                                temp_path.unlink(missing_ok=True)
                                return None
                            pdf_header_verified = True
                        bytes_read += len(chunk)
                        if bytes_read > self.max_size_bytes:
                            logger.warning("下载超过大小限制")
                            f.close()
                            temp_path.unlink(missing_ok=True)
                            return None
                        f.write(chunk)

            # 安全文件名
            safe_title = paper.dedup_key.replace(":", "_").replace("/", "_")[:120]
            final_path = self.output_dir / f"{safe_title}.pdf"
            temp_path.rename(final_path)
            logger.info("PDF 已保存: %s (%.1fMB)", final_path.name, bytes_read / 1024 / 1024)
            return final_path

        except Exception as e:
            logger.error("写入 PDF 失败: %s", e)
            temp_path.unlink(missing_ok=True)
            return None

    def _record(self, paper: Paper, status: DownloadStatus, file_path: str = "",
                source: str = "", url: str = "", error_msg: str = "") -> None:
        if self.history:
            record = DownloadRecord(
                dedup_key=paper.dedup_key,
                title=paper.title,
                doi=paper.doi,
                status=status,
                file_path=file_path,
                source=source or paper.source.value,
                url=url,
                error_msg=error_msg,
            )
            self.history.add(record)

    def close(self) -> None:
        self.session.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()