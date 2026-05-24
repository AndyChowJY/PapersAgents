"""多级文献去重引擎 — DOI > arXiv ID > 归一化标题哈希"""
from __future__ import annotations

import hashlib
import logging
import re
from collections import OrderedDict
from typing import Optional

from .models import Paper

logger = logging.getLogger(__name__)


class DedupEngine:
    """三级去重: DOI > arXiv ID > 标题哈希，支持跨源增量去重"""

    def __init__(self, max_size: int = 100_000):
        self._seen: OrderedDict[str, bool] = OrderedDict()
        self._max_size = max_size

    def is_duplicate(self, paper: Paper) -> bool:
        return paper.dedup_key in self._seen

    def register(self, paper: Paper) -> bool:
        """
        注册一篇论文，返回 True 表示新论文，False 表示重复。
        自动维护 LRU 淘汰。
        """
        key = paper.dedup_key
        if key in self._seen:
            # 移动到末尾 (LRU)
            self._seen.move_to_end(key)
            return False

        self._seen[key] = True
        self._seen.move_to_end(key)

        if len(self._seen) > self._max_size:
            # 淘汰最早的条目
            oldest = next(iter(self._seen))
            del self._seen[oldest]

        return True

    def dedup(self, papers: list[Paper]) -> list[Paper]:
        """对论文列表去重，保持原始顺序"""
        result: list[Paper] = []
        for p in papers:
            if self.register(p):
                result.append(p)
        logger.debug("去重: %d → %d (移除 %d)", len(papers), len(result), len(papers) - len(result))
        return result

    @staticmethod
    def normalize_title(title: str) -> str:
        t = title.lower().strip()
        t = re.sub(r'[^a-z0-9\s]', '', t)
        t = re.sub(r'\s+', ' ', t)
        return t

    @staticmethod
    def title_hash(title: str) -> str:
        return hashlib.sha256(DedupEngine.normalize_title(title).encode()).hexdigest()[:16]

    def size(self) -> int:
        return len(self._seen)

    def clear(self) -> None:
        self._seen.clear()


def compute_dedup_key(
    doi: Optional[str] = None,
    arxiv_id: Optional[str] = None,
    title: Optional[str] = None,
) -> str:
    """便捷函数: 计算去重键"""
    if doi:
        return f"doi:{doi.lower().strip()}"
    if arxiv_id:
        arxiv_clean = re.sub(r'^arxiv:', '', arxiv_id, flags=re.IGNORECASE).strip()
        return f"arxiv:{arxiv_clean}"
    if title:
        return f"title:{DedupEngine.title_hash(title)}"
    raise ValueError("至少提供 doi, arxiv_id, title 中的一个")