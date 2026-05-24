"""通用论文质量评分器 — 完全由 YAML 配置文件驱动"""
from __future__ import annotations

import logging
import math
from datetime import datetime
from pathlib import Path
from typing import Optional

import yaml

from ..core.models import Paper, QualityTier

logger = logging.getLogger(__name__)


class QualityScorer:
    """通用论文质量评分器，期刊分级、评分权重、筛选策略全部由配置驱动"""

    def __init__(
        self,
        whitelist_path: Optional[Path] = None,
        tier_weights: dict[str, float] | None = None,
        citation_weight: float = 0.3,
        recency_weight: float = 0.2,
        oa_bonus: float = 10.0,
    ):
        # 期刊分级: { "tier_1": {"nature", "science", ...}, "tier_2": {...}, ... }
        self.tier_journals: dict[str, set[str]] = {}
        self.tier_weights = tier_weights or {
            "tier_1": 40.0,
            "tier_2": 25.0,
            "tier_3": 15.0,
        }
        self.citation_weight = citation_weight
        self.recency_weight = recency_weight
        self.oa_bonus = oa_bonus

        if whitelist_path and whitelist_path.exists():
            self._load_whitelist(whitelist_path)

    def _load_whitelist(self, path: Path) -> None:
        """从 YAML 加载期刊分级白名单"""
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}

        for tier_name, journals in data.items():
            if isinstance(journals, list):
                self.tier_journals[tier_name] = {j.lower().strip() for j in journals if j.strip()}

        logger.info("已加载 %d 个期刊分级: %s", len(self.tier_journals), list(self.tier_journals.keys()))

    def add_tier_journals(self, tier_name: str, journals: set[str]) -> None:
        """动态添加期刊到某个分级"""
        if tier_name not in self.tier_journals:
            self.tier_journals[tier_name] = set()
        self.tier_journals[tier_name].update(j.lower().strip() for j in journals)

    def classify(self, paper: Paper) -> QualityTier:
        """根据 YAML 配置的期刊白名单分类论文"""
        journal = (paper.journal or "").lower().strip()
        if not journal:
            return QualityTier.UNKNOWN

        # 按优先级 TIER_1 > TIER_2 > TIER_3 依次匹配
        for tier_name in ["tier_1", "tier_2", "tier_3"]:
            if tier_name in self.tier_journals:
                for j in self.tier_journals[tier_name]:
                    if j in journal:
                        return QualityTier(tier_name)

        return QualityTier.OTHER

    def score(self, paper: Paper) -> float:
        """
        综合评分 (0-100):
        - 期刊分级基础分 (由 tier_weights 配置)
        - 被引加权 (log scale, 由 citation_weight 控制)
        - 时效性奖励 (由 recency_weight 控制)
        - OA 加分 (由 oa_bonus 控制)
        """
        score = 0.0

        # 期刊分级基础分
        tier = self.classify(paper)
        base_score = self.tier_weights.get(tier.value, 10.0)
        score += base_score

        # 被引加权
        citations = paper.citations or 0
        if citations > 0:
            citation_score = min(30.0, 10.0 * math.log10(citations + 1))
            score += citation_score * self.citation_weight

        # 时效性
        current_year = datetime.now().year
        if paper.year:
            age = current_year - paper.year
            if age <= 0:
                score += 20.0 * self.recency_weight
            elif age <= 3:
                score += 10.0 * self.recency_weight
            elif age <= 5:
                score += 5.0 * self.recency_weight

        # OA 加分
        if paper.is_oa:
            score += self.oa_bonus

        return min(100.0, score)

    def filter_high_quality(
        self,
        papers: list[Paper],
        min_score: float = 30.0,
        tier_1_ratio: float = 0.4,
    ) -> list[Paper]:
        """
        高质量筛选，优先保证顶级期刊比例
        Args:
            papers: 论文列表
            min_score: 最低分数阈值
            tier_1_ratio: 顶级期刊最低比例
        """
        scored = [(p, self.score(p)) for p in papers]
        for p, s in scored:
            p.quality_score = s
            p.quality_tier = self.classify(p)

        scored.sort(key=lambda x: x[1], reverse=True)

        total = len(scored)
        tier_1_papers = [(p, s) for p, s in scored if p.quality_tier == QualityTier.TIER_1]
        tier_2_papers = [(p, s) for p, s in scored if p.quality_tier == QualityTier.TIER_2]
        tier_3_papers = [(p, s) for p, s in scored if p.quality_tier == QualityTier.TIER_3]
        other_papers = [(p, s) for p, s in scored if p.quality_tier in (QualityTier.OTHER, QualityTier.UNKNOWN)]

        # TIER_1 论文保证最低比例
        target_tier_1 = int(total * tier_1_ratio)
        selected = [p for p, _ in tier_1_papers[:target_tier_1]]

        # 剩余按分数选
        remaining = tier_2_papers + tier_3_papers + other_papers
        remaining.sort(key=lambda x: x[1], reverse=True)
        selected.extend([p for p, _ in remaining])

        return selected