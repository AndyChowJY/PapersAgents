"""下载历史管理 — 基于 SQLite 的跨会话去重与状态追踪"""
from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .models import DownloadRecord, DownloadStatus

logger = logging.getLogger(__name__)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS download_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dedup_key TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    doi TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    file_path TEXT,
    file_size_mb REAL,
    source TEXT,
    url TEXT,
    error_msg TEXT,
    timestamp TEXT NOT NULL,
    retry_count INTEGER DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_dedup_key ON download_history(dedup_key);
CREATE INDEX IF NOT EXISTS idx_status ON download_history(status);
CREATE INDEX IF NOT EXISTS idx_timestamp ON download_history(timestamp);
"""


class DownloadHistory:
    """基于 SQLite 的下载历史，支持跨会话增量去重"""

    def __init__(self, db_path: str | Path = "data/history.db"):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(SCHEMA_SQL)
        self._conn.commit()

    def exists(self, dedup_key: str) -> bool:
        cur = self._conn.execute(
            "SELECT 1 FROM download_history WHERE dedup_key = ?",
            (dedup_key,),
        )
        return cur.fetchone() is not None

    def was_successful(self, dedup_key: str) -> bool:
        cur = self._conn.execute(
            "SELECT status FROM download_history WHERE dedup_key = ?",
            (dedup_key,),
        )
        row = cur.fetchone()
        return row is not None and row[0] == DownloadStatus.SUCCESS.value

    def get_failed_keys(self, limit: int = 1000) -> list[str]:
        cur = self._conn.execute(
            "SELECT dedup_key FROM download_history WHERE status = ? LIMIT ?",
            (DownloadStatus.FAILED.value, limit),
        )
        return [row[0] for row in cur.fetchall()]

    def add(self, record: DownloadRecord) -> None:
        self._conn.execute(
            """INSERT OR REPLACE INTO download_history
               (dedup_key, title, doi, status, file_path, file_size_mb,
                source, url, error_msg, timestamp)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                record.dedup_key,
                record.title,
                record.doi,
                record.status.value,
                record.file_path,
                record.file_size_mb,
                record.source,
                record.url,
                record.error_msg,
                record.timestamp,
            ),
        )
        self._conn.commit()

    def update_status(self, dedup_key: str, status: DownloadStatus,
                      file_path: str | None = None, error_msg: str | None = None) -> None:
        self._conn.execute(
            "UPDATE download_history SET status = ?, file_path = ?, error_msg = ?, "
            "retry_count = retry_count + 1 WHERE dedup_key = ?",
            (status.value, file_path, error_msg, dedup_key),
        )
        self._conn.commit()

    def stats(self) -> dict:
        cur = self._conn.execute("""
            SELECT status, COUNT(*) FROM download_history GROUP BY status
        """)
        by_status = {row[0]: row[1] for row in cur.fetchall()}
        total = sum(by_status.values())
        return {
            "total": total,
            "success": by_status.get("success", 0),
            "failed": by_status.get("failed", 0),
            "skipped": by_status.get("skipped", 0),
            "pending": by_status.get("pending", 0),
            "success_rate": by_status.get("success", 0) / total if total > 0 else 0.0,
        }

    def close(self) -> None:
        self._conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    # 兼容旧 JSON 格式的导入
    @classmethod
    def import_from_json(cls, db_path: str | Path, json_path: str | Path) -> int:
        json_path = Path(json_path)
        if not json_path.exists():
            return 0
        with open(json_path, encoding="utf-8") as f:
            data = json.load(f)

        history = cls(db_path)
        count = 0
        for record_data in data if isinstance(data, list) else data.get("records", []):
            try:
                record = DownloadRecord(
                    dedup_key=record_data.get("dedup_key", record_data.get("key", "")),
                    title=record_data.get("title", "Unknown"),
                    doi=record_data.get("doi"),
                    status=DownloadStatus(record_data.get("status", "success")),
                    file_path=record_data.get("file_path"),
                    source=record_data.get("source"),
                    timestamp=record_data.get("timestamp", datetime.now(timezone.utc).isoformat()),
                )
                history.add(record)
                count += 1
            except Exception:
                logger.warning("跳过无效记录: %s", record_data)
                continue

        history.close()
        logger.info("从 JSON 导入了 %d 条历史记录", count)
        return count