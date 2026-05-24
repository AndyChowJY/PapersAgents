"""CLI 入口 — PapersAgents 学术文献抓取系统"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

# 当作为脚本直接运行时，确保 src 在 sys.path 中
_here = Path(__file__).resolve()
if _here.parents[2] not in [Path(p).resolve() for p in sys.path]:
    sys.path.insert(0, str(_here.parents[2]))


def setup_logging(level: str = "INFO", log_file: str | None = None) -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stderr)]
    if log_file:
        Path(log_file).parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))

    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=handlers,
    )


def cmd_search(args: argparse.Namespace) -> int:
    """搜索子命令"""
    from src.core.config import AppConfig
    from src.sources.arxiv import ArxivAdapter
    from src.sources.pubmed import PubMedAdapter
    from src.sources.semantic_scholar import SemanticScholarAdapter
    from src.sources.openalex import OpenAlexAdapter
    from src.sources.crossref import CrossrefAdapter
    from src.sources.doj import DOAJAdapter
    from src.sources.europe_pmc import EuropePMCAdapter
    from src.sources.core import COREAdapter

    config = AppConfig.load(args.config)

    sources = [
        ArxivAdapter(proxy=config.http_proxy),
        PubMedAdapter(api_key=config.ncbi_api_key, proxy=config.http_proxy),
        SemanticScholarAdapter(api_key=config.s2_api_key, proxy=config.http_proxy),
        OpenAlexAdapter(contact_email=config.contact_email, proxy=config.http_proxy),
        CrossrefAdapter(contact_email=config.contact_email, proxy=config.http_proxy),
        DOAJAdapter(proxy=config.http_proxy),
        EuropePMCAdapter(proxy=config.http_proxy),
        COREAdapter(api_key=config.core_api_key, proxy=config.http_proxy),
    ]

    for src in sources:
        papers = src.search(args.query, max_results=args.max_results, year_from=args.year_from)
        print(f"\n[{src.name}] {len(papers)} papers found:")
        for p in papers[:5]:
            print(f"  - {p.title[:80]}... ({p.year}) [{p.quality_tier.value}]")
        src.close()
    return 0


def cmd_download(args: argparse.Namespace) -> int:
    """下载子命令"""
    from src.core.config import AppConfig
    from src.core.history import DownloadHistory
    from src.download.downloader import CascadePDFDownloader
    from src.pipeline.orchestrator import PipelineOrchestrator
    from src.sources.arxiv import ArxivAdapter
    from src.sources.pubmed import PubMedAdapter
    from src.sources.semantic_scholar import SemanticScholarAdapter
    from src.sources.openalex import OpenAlexAdapter
    from src.sources.crossref import CrossrefAdapter
    from src.sources.doj import DOAJAdapter
    from src.sources.europe_pmc import EuropePMCAdapter
    from src.sources.core import COREAdapter
    from src.sources.scihub import SciHubAdapter

    config = AppConfig.load(args.config)

    sources = [
        ArxivAdapter(proxy=config.http_proxy),
        PubMedAdapter(api_key=config.ncbi_api_key, proxy=config.http_proxy),
        SemanticScholarAdapter(api_key=config.s2_api_key, proxy=config.http_proxy),
        OpenAlexAdapter(contact_email=config.contact_email, proxy=config.http_proxy),
        CrossrefAdapter(contact_email=config.contact_email, proxy=config.http_proxy),
        DOAJAdapter(proxy=config.http_proxy),
        EuropePMCAdapter(proxy=config.http_proxy),
        COREAdapter(api_key=config.core_api_key, proxy=config.http_proxy),
    ]

    scihub = SciHubAdapter(proxy=config.http_proxy)

    with DownloadHistory(config.output_base_dir / "history.db") as history:
        downloader = CascadePDFDownloader(
            output_dir=config.download_dir,
            max_size_mb=config.max_pdf_size_mb,
            contact_email=config.contact_email,
            history=history,
            scihub_adapter=scihub,
        )
        orchestrator = PipelineOrchestrator(
            sources=sources,
            downloader=downloader,
            history=history,
            parallel=not args.no_parallel,
            max_workers=config.parallel_workers,
        )

        keywords = args.keywords.split(",") if args.keywords else []
        if not keywords:
            print("错误: 请使用 --keywords 指定搜索关键词（逗号分隔）")
            return 1
        result = orchestrator.run(
            keywords=keywords,
            max_results_per_source=args.max_results,
            year_from=args.year_from,
            year_to=args.year_to,
            download=True,
        )
        orchestrator.close()

        print(f"\n结果: 搜索 {result.total_found} → 去重 {result.after_dedup} → 下载 {result.downloaded} (失败 {result.failed})")
        print(f"耗时: {result.elapsed_seconds:.1f}s")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="PapersAgents - 学术文献抓取系统",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--config", "-c", default=None, help="YAML 配置文件路径")
    parser.add_argument("--log-level", default="INFO", help="日志级别")

    subparsers = parser.add_subparsers(dest="command", help="子命令")

    # search
    p_search = subparsers.add_parser("search", help="搜索论文元数据")
    p_search.add_argument("--query", "-q", required=True, help="搜索关键词")
    p_search.add_argument("--max-results", "-n", type=int, default=200)
    p_search.add_argument("--year-from", type=int, default=None)
    p_search.add_argument("--year-to", type=int, default=None)

    # download
    p_dl = subparsers.add_parser("download", help="搜索并下载 PDF")
    p_dl.add_argument("--keywords", "-k", default=None, help="关键词列表（逗号分隔）")
    p_dl.add_argument("--max-results", "-n", type=int, default=200)
    p_dl.add_argument("--year-from", type=int, default=None)
    p_dl.add_argument("--year-to", type=int, default=None)
    p_dl.add_argument("--no-parallel", action="store_true", help="禁用并行搜索")

    # status
    p_status = subparsers.add_parser("status", help="查看下载状态与配额")

    args = parser.parse_args()

    setup_logging(args.log_level if hasattr(args, "log_level") else "INFO")

    if args.command == "search":
        return cmd_search(args)
    elif args.command == "download":
        return cmd_download(args)
    elif args.command == "status":
        print("status 命令待实现")
        return 0
    else:
        parser.print_help()
        return 1


if __name__ == "__main__":
    sys.exit(main())