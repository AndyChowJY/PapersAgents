"""文献仓库 — SQLite CRUD 操作"""
from __future__ import annotations

import json
import logging
import sqlite3
from pathlib import Path
from typing import Optional

from ..core.models import Paper

logger = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS papers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dedup_key TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    authors TEXT,
    year INTEGER,
    journal TEXT,
    doi TEXT,
    arxiv_id TEXT,
    pmid TEXT,
    pmcid TEXT,
    abstract TEXT,
    source TEXT,
    is_oa INTEGER DEFAULT 0,
    oa_url TEXT,
    pdf_url TEXT,
    citations INTEGER DEFAULT 0,
    quality_tier TEXT,
    quality_score REAL DEFAULT 0.0,
    fetched_at TEXT,
    source_url TEXT,
    metadata_json TEXT
);

CREATE INDEX IF NOT EXISTS idx_papers_dedup ON papers(dedup_key);
CREATE INDEX IF NOT EXISTS idx_papers_doi ON papers(doi);
CREATE INDEX IF NOT EXISTS idx_papers_year ON papers(year);
CREATE INDEX IF NOT EXISTS idx_papers_tier ON papers(quality_tier);
"""


class PaperRepository:
    def __init__(self, db_path: str | Path = "data/papers.db"):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    def insert(self, paper: Paper) -> bool:
        try:
            self._conn.execute(
                """INSERT OR IGNORE INTO papers
                   (dedup_key, title, authors, year, journal, doi, arxiv_id,
                    pmid, pmcid, abstract, source, is_oa, oa_url, pdf_url,
                    citations, quality_tier, quality_score, fetched_at, source_url, metadata_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    paper.dedup_key, paper.title,
                    json.dumps(paper.authors, ensure_ascii=False),
                    paper.year, paper.journal, paper.doi, paper.arxiv_id,
                    paper.pmid, paper.pmcid, paper.abstract,
                    paper.source.value, int(paper.is_oa), paper.oa_url, paper.pdf_url,
                    paper.citations, paper.quality_tier.value, paper.quality_score,
                    paper.fetched_at.isoformat(), paper.source_url,
                    json.dumps(paper.to_dict(), ensure_ascii=False),
                ),
            )
            self._conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False
        except Exception:
            logger.exception("插入论文失败: %s", paper.dedup_key)
            return False

    def batch_insert(self, papers: list[Paper]) -> int:
        count = 0
        for p in papers:
            if self.insert(p):
                count += 1
        return count

    def exists(self, dedup_key: str) -> bool:
        cur = self._conn.execute("SELECT 1 FROM papers WHERE dedup_key = ?", (dedup_key,))
        return cur.fetchone() is not None

    def count(self) -> int:
        cur = self._conn.execute("SELECT COUNT(*) FROM papers")
        return cur.fetchone()[0]

    def close(self) -> None:
        self._conn.close()