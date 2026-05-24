"""统一配置管理 — 支持 YAML + 环境变量 + .env 三层覆盖"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import yaml
from dotenv import load_dotenv


def _load_env(env_file: str | None = None) -> None:
    """加载 .env 文件，环境变量优先级高于 .env"""
    if env_file is None:
        env_file = str(Path(__file__).resolve().parents[3] / ".env")
    if os.path.exists(env_file):
        load_dotenv(env_file, override=False)


def _env(key: str, default: str = "") -> str:
    return os.environ.get(key, default)


def _env_int(key: str, default: int) -> int:
    val = os.environ.get(key, "")
    return int(val) if val.isdigit() else default


def _env_float(key: str, default: float) -> float:
    try:
        return float(os.environ.get(key, ""))
    except ValueError:
        return default


@dataclass
class SourceConfig:
    name: str
    base_url: str
    api_key_env: str = ""
    rate_limit: float = 1.0
    max_results_per_request: int = 100
    max_retries: int = 3
    min_interval: float = 1.0
    timeout: int = 30
    enabled: bool = True

    def get_api_key(self) -> Optional[str]:
        if not self.api_key_env:
            return None
        val = _env(self.api_key_env, "")
        return val if val else None


@dataclass
class AppConfig:
    """全局应用配置"""
    # 项目根目录
    project_root: Path = field(default_factory=lambda: Path(__file__).resolve().parents[3])

    # API Keys
    ncbi_api_key: str = ""
    s2_api_key: str = ""
    core_api_key: str = ""
    contact_email: str = ""

    # 代理
    http_proxy: Optional[str] = None
    https_proxy: Optional[str] = None
    proxy_list: list[str] = field(default_factory=list)

    # 数据源配置
    sources: dict[str, SourceConfig] = field(default_factory=dict)

    # 输出目录
    output_base_dir: Path = Path("./lit_results")
    log_dir: Path = Path("./logs")
    download_dir: Path = Path("./downloads")

    # 抓取参数
    max_pdf_size_mb: int = 50
    default_max_results: int = 200
    default_download_delay: float = 3.0
    parallel_workers: int = 4

    # 日志
    log_level: str = "INFO"
    log_file: str = "./logs/crawler.log"

    # 关键字文件
    keywords_file: Optional[Path] = None
    journal_whitelist_file: Optional[Path] = None

    @classmethod
    def load(cls, config_yaml: str | None = None, env_file: str | None = None) -> "AppConfig":
        """三层加载: YAML 基础 → .env 覆盖 → 环境变量覆盖"""
        _load_env(env_file)

        if config_yaml is None:
            config_yaml = str(Path(__file__).resolve().parents[3] / "config" / "settings.yaml")

        config = cls()
        config.project_root = Path(config_yaml).resolve().parents[1]

        if os.path.exists(config_yaml):
            with open(config_yaml, encoding="utf-8") as f:
                yaml_data: dict[str, Any] = yaml.safe_load(f) or {}
            config._apply_yaml(yaml_data)

        config._apply_env()
        return config

    def _apply_yaml(self, data: dict[str, Any]) -> None:
        crawler = data.get("crawler", {})
        self.max_pdf_size_mb = crawler.get("max_pdf_size_mb", self.max_pdf_size_mb)
        self.default_max_results = crawler.get("default_max_results", self.default_max_results)
        self.default_download_delay = crawler.get("default_download_delay", self.default_download_delay)
        self.parallel_workers = crawler.get("parallel_workers", self.parallel_workers)

        output = data.get("output", {})
        self.output_base_dir = Path(output.get("base_dir", self.output_base_dir))
        self.log_dir = Path(output.get("log_dir", self.log_dir))
        self.download_dir = Path(output.get("download_dir", self.download_dir))

        logging_cfg = data.get("logging", {})
        self.log_level = logging_cfg.get("level", self.log_level)
        self.log_file = logging_cfg.get("file", self.log_file)

        for src_name, src_data in data.get("sources", {}).items():
            self.sources[src_name] = SourceConfig(
                name=src_name,
                base_url=src_data.get("base_url", ""),
                api_key_env=src_data.get("api_key_env", ""),
                rate_limit=src_data.get("rate_limit", 1.0),
                max_results_per_request=src_data.get("max_results_per_request", 100),
                max_retries=src_data.get("max_retries", 3),
                min_interval=src_data.get("min_interval", 1.0),
                timeout=src_data.get("timeout", 30),
                enabled=src_data.get("enabled", True),
            )

    def _apply_env(self) -> None:
        self.ncbi_api_key = _env("NCBI_API_KEY", self.ncbi_api_key)
        self.s2_api_key = _env("S2_API_KEY", self.s2_api_key)
        self.core_api_key = _env("CORE_API_KEY", self.core_api_key)
        self.contact_email = _env("CONTACT_EMAIL", self.contact_email)

        http_proxy = _env("HTTP_PROXY", "")
        if http_proxy:
            self.http_proxy = http_proxy
        https_proxy = _env("HTTPS_PROXY", "")
        if https_proxy:
            self.https_proxy = https_proxy

        proxy_list_str = _env("PROXY_LIST", "")
        if proxy_list_str:
            self.proxy_list = [p.strip() for p in proxy_list_str.split(",") if p.strip()]

        self.max_pdf_size_mb = _env_int("MAX_PDF_SIZE_MB", self.max_pdf_size_mb)
        self.default_max_results = _env_int("DEFAULT_MAX_RESULTS", self.default_max_results)
        self.default_download_delay = _env_float("DEFAULT_DOWNLOAD_DELAY", self.default_download_delay)
        self.parallel_workers = _env_int("PARALLEL_WORKERS", self.parallel_workers)
        self.log_level = _env("LOG_LEVEL", self.log_level)
        self.log_file = _env("LOG_FILE", self.log_file)

    def get_source_config(self, name: str) -> SourceConfig:
        return self.sources.get(name, SourceConfig(name=name, base_url=""))