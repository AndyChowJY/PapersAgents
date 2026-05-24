"""HTTP Session 工厂 — 连接池、代理、统一请求头"""
from __future__ import annotations

import logging
from typing import Optional

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 30
DEFAULT_POOL_CONNECTIONS = 20
DEFAULT_POOL_MAXSIZE = 20
DEFAULT_RETRIES = 3


def create_session(
    proxy: Optional[str] = None,
    contact_email: str = "",
    timeout: int = DEFAULT_TIMEOUT,
    pool_connections: int = DEFAULT_POOL_CONNECTIONS,
    pool_maxsize: int = DEFAULT_POOL_MAXSIZE,
    retries: int = DEFAULT_RETRIES,
) -> requests.Session:
    """创建配置好的 requests.Session，含连接池和重试"""
    session = requests.Session()

    retry_strategy = Retry(
        total=retries,
        backoff_factor=1.0,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET", "POST"],
    )
    adapter = HTTPAdapter(
        pool_connections=pool_connections,
        pool_maxsize=pool_maxsize,
        max_retries=retry_strategy,
    )
    session.mount("https://", adapter)
    session.mount("http://", adapter)

    headers = {
        "User-Agent": "PapersAgents/1.0 (mailto:{})".format(contact_email or "user@example.com"),
        "Accept": "application/json",
        "Accept-Encoding": "gzip, deflate",
        "Connection": "keep-alive",
    }
    session.headers.update(headers)

    if proxy:
        session.proxies.update({"http": proxy, "https": proxy})
        logger.info("使用代理: %s", proxy)

    return session


def destroy_session(session: requests.Session) -> None:
    """安全关闭 session，释放连接池"""
    try:
        session.close()
    except Exception:
        pass