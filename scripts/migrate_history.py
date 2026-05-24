"""从旧 JSON 下载历史迁移到新 SQLite 数据库"""
import argparse
import json
import sys
from pathlib import Path

# 添加项目根路径
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.core.history import DownloadHistory


def main():
    parser = argparse.ArgumentParser(description="从 JSON 格式迁移下载历史到 SQLite")
    parser.add_argument("json_path", help="旧 JSON 历史文件路径")
    parser.add_argument("--db-path", default="data/history.db", help="目标 SQLite 数据库路径")
    args = parser.parse_args()

    count = DownloadHistory.import_from_json(args.db_path, args.json_path)
    print(f"迁移完成：{count} 条记录已导入到 {args.db_path}")


if __name__ == "__main__":
    main()