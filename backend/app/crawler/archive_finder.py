"""
Archive and listing discovery for Sieve (Take-Home: Analogous Document Discovery).

Assignment: find "all other analogous reports" and "all historical" editions from
the same source. This module implements strategies to discover listing/archive
pages and year-variant URLs so we don't rely only on the single seed link.
"""
from __future__ import annotations

import asyncio
import re
from datetime import datetime

from app.models import CrawledLink
from app.utils.http_client import fetch_page, head_check
from app.utils.trace import trace
from app.utils.url_utils import (
    get_parent_urls,
    is_same_domain,
    replace_year_in_url,
    url_contains_year,
)

# Keywords that indicate a link leads to an archive or "previous editions"
# page (assignment: "find all other analogous reports" — we follow these to get
# full lists of historical documents).
_ARCHIVE_KEYWORDS_STRONG = re.compile(
    r"(previous.edition|previous.issue|past.edition|past.issue|all.?report|back.?issue|see.?all.?report|archive.?of|earlier.edition|older.edition|previous.report|past.report)",
    re.IGNORECASE,
)

# Medium-confidence keywords - match in anchor text only (not context, to avoid nav pollution)
_ARCHIVE_KEYWORDS_MEDIUM = re.compile(
    r"(archive|previous|publications|library|editions|reports)",
    re.IGNORECASE,
)

_YEAR_RANGE = range(datetime.now().year + 1, 1994, -1)


async def find_year_siblings(seed_url: str) -> list[str]:
    """
    When the seed URL contains a year (e.g. .../reports/2024/annual-report-2024),
    generate candidate URLs for other years and probe them (assignment: "earlier or
    later years of that annual report series"). Handles inconsistent naming across years.
    """
    year = url_contains_year(seed_url)
    if not year:
        trace(f"[archive.year_siblings] seed={seed_url} has_no_year=true")
        return []

    candidates = []
    for y in _YEAR_RANGE:
        if str(y) == year:
            continue
        candidate = replace_year_in_url(seed_url, year, str(y))
        candidates.append(candidate)

    # Probe in parallel, limited concurrency
    sem = asyncio.Semaphore(5)
    valid: list[str] = []

    async def _check(url: str) -> None:
        async with sem:
            if await head_check(url):
                valid.append(url)

    await asyncio.gather(*[_check(u) for u in candidates])
    trace(
        f"[archive.year_siblings] seed={seed_url} generated={len(candidates)} valid={len(valid)}"
    )
    return valid


def find_archive_links(links: list[CrawledLink], seed_url: str) -> list[CrawledLink]:
    """Find links that likely lead to archive/listing pages, ranked by confidence."""
    from urllib.parse import urlparse

    seed_path_prefix = urlparse(seed_url).path.rstrip("/")
    scored: list[tuple[float, CrawledLink]] = []

    for link in links:
        if not is_same_domain(link.url, seed_url):
            continue
        if link.link_type != "page":
            continue

        score = 0.0
        combined = f"{link.anchor_text} {link.context}"

        # Strong keyword match in combined text
        if _ARCHIVE_KEYWORDS_STRONG.search(combined):
            score += 1.0

        # Medium keyword match - only in anchor text (avoids nav noise)
        if _ARCHIVE_KEYWORDS_MEDIUM.search(link.anchor_text):
            score += 0.5

        # Bonus: URL is under the same path as the seed
        link_path = urlparse(link.url).path
        if link_path.startswith(seed_path_prefix):
            score += 0.3

        # Penalty: single-char anchor text (like "A", "B", "C" nav links)
        if len(link.anchor_text.strip()) <= 2:
            score -= 1.0

        # Penalty: URL clearly leads to a different section of the site
        if "/tools/" in link.url or "/a-z/" in link.url:
            score -= 1.0

        if score > 0:
            scored.append((score, link))

    scored.sort(key=lambda x: x[0], reverse=True)
    ranked = [link for _, link in scored]
    trace(
        f"[archive.find_links] seed={seed_url} scanned={len(links)} "
        f"archive_candidates={len(ranked)}"
    )
    return ranked


async def find_parent_listing_pages(seed_url: str) -> list[str]:
    parents = get_parent_urls(seed_url)
    valid = []
    for parent in parents[:3]:
        try:
            html, status = await fetch_page(parent)
            if status < 400:
                from app.crawler.link_extractor import extract_links

                links = extract_links(html, parent, depth=0)
                pdf_count = sum(1 for l in links if l.link_type == "pdf")
                # A page with 3+ PDF links is likely a listing page
                if pdf_count >= 3:
                    valid.append(parent)
        except Exception:
            continue
    trace(
        f"[archive.parent_pages] seed={seed_url} checked={min(len(parents), 3)} valid={len(valid)}"
    )
    return valid


async def search_site(
    search_url: str, query: str, base_url: str
) -> list[CrawledLink]:
    from urllib.parse import urlencode

    from app.crawler.link_extractor import extract_links

    # Try common search parameter names
    for param in ["q", "query", "search", "s", "keyword"]:
        try:
            sep = "&" if "?" in search_url else "?"
            url = f"{search_url}{sep}{urlencode({param: query})}"
            html, status = await fetch_page(url)
            if status < 400:
                links = extract_links(html, url, depth=1)
                if links:
                    trace(
                        f"[archive.search_site] search_url={search_url} param={param} "
                        f"query={query!r} links={len(links)}"
                    )
                    return links
        except Exception:
            continue
    trace(f"[archive.search_site] search_url={search_url} query={query!r} links=0")
    return []
