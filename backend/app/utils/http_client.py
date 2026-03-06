from __future__ import annotations

import asyncio
import time
from collections import defaultdict
from typing import Callable, TypeVar

import httpx

from app.config import settings
from app.utils.trace import trace

_domain_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
_last_request_time: dict[str, float] = {}

_client: httpx.AsyncClient | None = None

T = TypeVar("T")


def get_client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            timeout=httpx.Timeout(20.0, connect=10.0),
            follow_redirects=True,
            headers={
                "User-Agent": "Sieve/1.0 (Document Discovery Tool)"
            },
            limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
        )
    return _client


async def _rate_limited(domain: str, fn: Callable) -> T:
    """Serialize requests to the same domain with a delay between them."""
    lock = _domain_locks[domain]
    async with lock:
        now = time.monotonic()
        last = _last_request_time.get(domain, 0)
        delay = settings.request_delay_seconds - (now - last)
        if delay > 0:
            trace(f"[http.rate_limit] domain={domain} sleep={delay:.2f}s")
            await asyncio.sleep(delay)
        try:
            return await fn()
        finally:
            _last_request_time[domain] = time.monotonic()


async def fetch_page(url: str) -> tuple[str, int]:
    from app.utils.url_utils import extract_domain

    domain = extract_domain(url)
    client = get_client()
    trace(f"[http.fetch] GET url={url} domain={domain}")
    resp = await _rate_limited(domain, lambda: client.get(url))
    trace(f"[http.fetch] status={resp.status_code} url={url}")
    return resp.text, resp.status_code


async def head_check(url: str) -> bool:
    from app.utils.url_utils import extract_domain

    domain = extract_domain(url)
    client = get_client()
    try:
        trace(f"[http.head] HEAD url={url} domain={domain}")
        resp = await _rate_limited(domain, lambda: client.head(url))
        trace(f"[http.head] status={resp.status_code} url={url}")
        return resp.status_code < 400
    except httpx.HTTPError:
        trace(f"[http.head] failed url={url}")
        return False


async def download_bytes(url: str) -> bytes:
    from app.utils.url_utils import extract_domain

    domain = extract_domain(url)
    client = get_client()
    trace(f"[http.download] GET bytes url={url} domain={domain}")
    resp = await _rate_limited(domain, lambda: client.get(url))
    resp.raise_for_status()
    trace(f"[http.download] status={resp.status_code} bytes={len(resp.content)} url={url}")
    return resp.content
