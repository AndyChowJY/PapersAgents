"""流水线编排器 — 搜索 → 去重 → 筛选 → 下载 全流程"""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from ..core.models import Paper, CrawlStats, PaperSource
from ..core.dedup import DedupEngine
from ..core.history import DownloadHistory
from ..sources.base import BaseSource
from ..download.downloader import CascadePDFDownloader

logger = logging.getLogger(__name__)


@dataclass
class PipelineResult:
    keywords: list[str]
    papers: list[Paper] = field(default_factory=list)
    stats: dict[str, CrawlStats] = field(default_factory=dict)
    total_found: int = 0
    after_dedup: int = 0
    downloaded: int = 0
    failed: int = 0
    elapsed_seconds: float = 0.0


class PipelineOrchestrator:
    """搜索→去重→筛选→下载 全流程编排"""

    def __init__(
        self,
        sources: list[BaseSource],
        downloader: CascadePDFDownloader,
        dedup: Optional[DedupEngine] = None,
        history: Optional[DownloadHistory] = None,
        parallel: bool = True,
        max_workers: int = 4,
    ):
        self.sources = sources
        self.downloader = downloader
        self.dedup = dedup or DedupEngine()
        self.history = history
        self.parallel = parallel
        self.max_workers = max_workers

    def run(
        self,
        keywords: list[str],
        max_results_per_source: int = 200,
        year_from: Optional[int] = None,
        year_to: Optional[int] = None,
        download: bool = True,
    ) -> PipelineResult:
        result = PipelineResult(keywords=keywords)
        t_start = time.monotonic()

        # Phase 1: 并行搜索所有数据源
        all_papers: list[Paper] = []
        for keyword in keywords:
            logger.info("搜索关键词: '%s'", keyword)
            if self.parallel and len(self.sources) > 1:
                batch = self._search_parallel(keyword, max_results_per_source, year_from, year_to)
            else:
                batch = self._search_sequential(keyword, max_results_per_source, year_from, year_to)
            all_papers.extend(batch)

        result.total_found = len(all_papers)
        logger.info("Phase 1 完成: 总计 %d papers (原始)", result.total_found)

        # Phase 2: 跨源去重
        unique_papers = self.dedup.dedup(all_papers)
        result.after_dedup = len(unique_papers)
        result.papers = unique_papers
        logger.info("Phase 2 完成: 去重后 %d papers (移除 %d)", result.after_dedup, result.total_found - result.after_dedup)

        # Phase 3: 下载 (optional)
        if download:
            for paper in unique_papers:
                filepath = self.downloader.download(paper)
                if filepath:
                    result.downloaded += 1
                else:
                    result.failed += 1

            logger.info("Phase 3 完成: 下载 %d, 失败 %d", result.downloaded, result.failed)

        result.elapsed_seconds = time.monotonic() - t_start
        logger.info("流水线完成，耗时 %.1fs", result.elapsed_seconds)
        return result

    def _search_parallel(
        self, keyword: str, max_results: int, year_from: Optional[int], year_to: Optional[int]
    ) -> list[Paper]:
        papers: list[Paper] = []
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = {
                executor.submit(src.search, keyword, max_results, year_from, year_to): src
                for src in self.sources if src.enabled
            }
            for future in as_completed(futures):
                src = futures[future]
                try:
                    batch = future.result()
                    logger.info("[%s] 搜索 '%s': %d papers", src.name, keyword, len(batch))
                    papers.extend(batch)
                except Exception as e:
                    logger.error("[%s] 搜索异常: %s", src.name, e)
        return papers

    def _search_sequential(
        self, keyword: str, max_results: int, year_from: Optional[int], year_to: Optional[int]
    ) -> list[Paper]:
        papers: list[Paper] = []
        for src in self.sources:
            if not src.enabled:
                continue
            try:
                batch = src.search(keyword, max_results, year_from, year_to)
                logger.info("[%s] 搜索 '%s': %d papers", src.name, keyword, len(batch))
                papers.extend(batch)
            except Exception as e:
                logger.error("[%s] 搜索异常: %s", src.name, e)
        return papers

    def close(self) -> None:
        for src in self.sources:
            src.close()
        self.downloader.close()