"""数据模型定义 — Paper, CrawlStats, DownloadHistory"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Optional


class PaperSource(str, Enum):
    ARXIV = "arxiv"
    PUBMED = "pubmed"
    SEMANTIC_SCHOLAR = "semantic_scholar"
    OPENALEX = "openalex"
    CROSSREF = "crossref"
    DOAJ = "doaj"
    EUROPE_PMC = "europe_pmc"
    CORE = "core"
    UNPAYWALL = "unpaywall"
    SCIHUB = "scihub"
    LOCAL = "local"


class QualityTier(str, Enum):
    """通用期刊质量分级 — 具体期刊列表从 YAML 配置加载"""
    TIER_1 = "tier_1"      # 用户自定义的顶级期刊
    TIER_2 = "tier_2"      # 用户自定义的优秀期刊
    TIER_3 = "tier_3"      # 用户自定义的良好期刊
    OTHER = "other"        # 其他期刊
    UNKNOWN = "unknown"    # 未知/无法判断


class DownloadStatus(str, Enum):
    PENDING = "pending"
    SUCCESS = "success"
    FAILED = "failed"
    SKIPPED = "skipped"  # 已存在或超出大小限制


@dataclass
class Paper:
    """标准化论文元数据"""
    title: str
    authors: list[str] = field(default_factory=list)
    year: Optional[int] = None
    journal: Optional[str] = None
    doi: Optional[str] = None
    arxiv_id: Optional[str] = None
    pmid: Optional[str] = None
    pmcid: Optional[str] = None
    abstract: Optional[str] = None
    source: PaperSource = PaperSource.UNKNOWN

    # OA 相关
    is_oa: bool = False
    oa_url: Optional[str] = None
    pdf_url: Optional[str] = None

    # 质量相关
    citations: int = 0
    quality_tier: QualityTier = QualityTier.UNKNOWN
    quality_score: float = 0.0

    # 元数据
    fetched_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    source_url: Optional[str] = None

    @property
    def dedup_key(self) -> str:
        """三级去重键: DOI > arXiv ID > 归一化标题哈希"""
        if self.doi:
            return f"doi:{self.doi.lower().strip()}"
        if self.arxiv_id:
            arxiv_clean = re.sub(r'^arxiv:', '', self.arxiv_id, flags=re.IGNORECASE).strip()
            return f"arxiv:{arxiv_clean}"
        return f"title:{self._normalize_title()}"

    def _normalize_title(self) -> str:
        """归一化标题用于去重比对"""
        t = self.title.lower().strip()
        t = re.sub(r'[^a-z0-9\s]', '', t)
        t = re.sub(r'\s+', ' ', t)
        return hashlib.sha256(t.encode()).hexdigest()[:16]

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "authors": self.authors,
            "year": self.year,
            "journal": self.journal,
            "doi": self.doi,
            "arxiv_id": self.arxiv_id,
            "pmid": self.pmid,
            "pmcid": self.pmcid,
            "abstract": self.abstract,
            "source": self.source.value,
            "is_oa": self.is_oa,
            "oa_url": self.oa_url,
            "pdf_url": self.pdf_url,
            "citations": self.citations,
            "quality_tier": self.quality_tier.value,
            "quality_score": self.quality_score,
            "fetched_at": self.fetched_at.isoformat(),
            "source_url": self.source_url,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Paper":
        return cls(
            title=d["title"],
            authors=d.get("authors", []),
            year=d.get("year"),
            journal=d.get("journal"),
            doi=d.get("doi"),
            arxiv_id=d.get("arxiv_id"),
            pmid=d.get("pmid"),
            pmcid=d.get("pmcid"),
            abstract=d.get("abstract"),
            source=PaperSource(d.get("source", "unknown")),
            is_oa=d.get("is_oa", False),
            oa_url=d.get("oa_url"),
            pdf_url=d.get("pdf_url"),
            citations=d.get("citations", 0),
            quality_tier=QualityTier(d.get("quality_tier", "UNKNOWN")),
            quality_score=d.get("quality_score", 0.0),
            source_url=d.get("source_url"),
        )


@dataclass
class CrawlStats:
    source_name: str
    keyword: str
    total_found: int = 0
    after_dedup: int = 0
    download_success: int = 0
    download_failed: int = 0
    elapsed_seconds: float = 0.0
    api_requests: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def search_success_rate(self) -> float:
        if self.total_found == 0:
            return 0.0
        return self.after_dedup / self.total_found

    @property
    def download_success_rate(self) -> float:
        total = self.download_success + self.download_failed
        if total == 0:
            return 0.0
        return self.download_success / total


@dataclass
class DownloadRecord:
    dedup_key: str
    title: str
    doi: Optional[str]
    status: DownloadStatus
    file_path: Optional[str] = None
    file_size_mb: Optional[float] = None
    source: Optional[str] = None
    url: Optional[str] = None
    error_msg: Optional[str] = None
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())