"""
Crawler for Sieve (Take-Home: Analogous Document Discovery and Validation).

Handles both assignment input cases:
- Specific document link: URL points to one instance (e.g. 2024 annual report);
  we find all other analogous reports from the same source.
- Title-based search: report title + possibly homepage link; we use title and
  page contents to find matching documents (e.g. CBO Demographic Outlook).

Discovery is designed to be comprehensive (multiple strategies) and then
filtered for relevance in filters.py.
"""
from __future__ import annotations

import logging
from typing import Callable, Optional

from app.config import settings
from app.crawler.archive_finder import (
    find_archive_links,
    find_parent_listing_pages,
    find_year_siblings,
    search_site,
)
from app.crawler.link_extractor import (
    detect_search_form,
    extract_links,
    is_spa_shell,
)
from app.models import CrawledLink, ProgressEvent
from app.utils.http_client import fetch_page
from app.utils.trace import trace
from app.utils.url_utils import is_pdf_url, is_same_domain

logger = logging.getLogger(__name__)


async def _fetch_with_js_fallback(url: str) -> str:
    """Fetch HTML via httpx; if page looks like an SPA shell (little static HTML), retry with Playwright to get client-rendered content."""
    logger.info("[crawl.fetch] GET %s", url)
    trace(f"[crawl.fetch] GET {url}")
    html, status = await fetch_page(url)
    logger.info("[crawl.fetch] status=%s url=%s", status, url)
    trace(f"[crawl.fetch] status={status} url={url}")
    if status >= 400:
        trace(f"[crawl.fetch] fail status={status} url={url}")
        raise RuntimeError(f"HTTP {status} for {url}")

    if is_spa_shell(html):
        logger.info("[crawl.fetch] SPA shell detected, trying Playwright: %s", url)
        trace(f"[crawl.fetch] spa_detected url={url} trying_playwright=true")
        try:
            return await _fetch_with_playwright(url)
        except Exception as e:
            logger.warning(f"Playwright fallback failed for {url}: {e}")
            trace(f"[crawl.fetch] playwright_failed url={url} error={e}")
    return html


async def _fetch_with_playwright(url: str) -> str:
    """Load URL in headless Chromium and return final HTML (used when is_spa_shell detected)."""
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        await page.goto(url, wait_until="networkidle", timeout=15000)
        html = await page.content()
        await browser.close()
    return html


async def crawl(
    seed_url: str,
    title_hint: Optional[str] = None,
    on_progress: Optional[Callable] = None,
) -> tuple[list[CrawledLink], str | None]:
    """
    Crawl starting from seed_url. Returns (all_links, seed_document_url).

    seed_document_url is one representative PDF we use to define the series
    (SeriesIdentity) in the analyzer. Assignment says to "open and inspect documents"
    to confirm they match; we need one canonical document to describe the series.
    If the user gave an HTML page, we pick a PDF from that page (or use page content
    if no PDF is found).
    """
    all_links: list[CrawledLink] = []
    visited: set[str] = set()
    seed_document_url: str | None = None
    pages_crawled = 0
    # Tracks how much expansion happened after the initial seed page extraction.
    # This is used to stop runaway crawling while still keeping discovery broad.
    extra_links = 0
    max_links = settings.max_links
    trace(f"[crawl.start] seed={seed_url} title_hint={title_hint!r} max_links={max_links}")

    def _enough_links() -> bool:
        return extra_links >= max_links

    async def _emit(msg: str) -> None:
        if on_progress:
            await on_progress(ProgressEvent(
                stage="crawling",
                message=msg,
                progress=min(pages_crawled / settings.max_pages, 0.9),
            ))

    # Case 1 — Specific document link (assignment Example 2 & 4: NBIM annual report,
    # Vietnamese export report). User linked directly to one report; we use it as seed
    # and discover siblings (year substitution, parent listings).
    if is_pdf_url(seed_url):
        seed_document_url = seed_url
        trace(f"[crawl.case] mode=pdf seed_document_url={seed_document_url}")
        await _emit("Seed URL is a PDF. Looking for sibling documents...")

        # Try year-based siblings
        siblings = await find_year_siblings(seed_url)
        trace(f"[crawl.pdf] year_siblings={len(siblings)}")
        for s in siblings:
            all_links.append(CrawledLink(
                url=s, anchor_text="", context="year-sibling",
                link_type="pdf", depth=0,
            ))

        # Try parent directory listing
        parent_pages = await find_parent_listing_pages(seed_url)
        trace(f"[crawl.pdf] parent_pages={len(parent_pages)}")
        for parent_url in parent_pages:
            html = await _fetch_with_js_fallback(parent_url)
            links = extract_links(html, parent_url, depth=1)
            all_links.extend(links)
            pages_crawled += 1

        trace(
            f"[crawl.done] mode=pdf links={len(all_links)} pages_crawled={pages_crawled}"
        )
        await _emit(f"Found {len(all_links)} links from siblings and parent pages")
        return all_links, seed_document_url

    # Case 2 — HTML page (assignment Example 1 & 3: EIA monthly page, CBO homepage).
    # Extract links, pick one PDF as seed document, then run multiple discovery strategies.
    await _emit(f"Fetching seed page: {seed_url}")
    html = await _fetch_with_js_fallback(seed_url)
    visited.add(seed_url)
    pages_crawled += 1

    seed_links = extract_links(html, seed_url, depth=0)
    all_links.extend(seed_links)
    trace(f"[crawl.seed] seed_links={len(seed_links)}")
    await _emit(f"Found {len(seed_links)} links on seed page")

    # Choose one PDF as the "seed document" to define the series (analyzer will
    # extract SeriesIdentity from it). Prefer one whose anchor matches the optional
    # title (assignment: "title-based search" — use title to find the right document).
    pdf_links = [l for l in seed_links if l.link_type == "pdf"]
    if pdf_links:
        trace(f"[crawl.seed] pdf_links={len(pdf_links)}")
        if title_hint:
            for pl in pdf_links:
                if any(w.lower() in pl.anchor_text.lower() for w in title_hint.split() if len(w) > 3):
                    seed_document_url = pl.url
                    break
        if not seed_document_url:
            seed_document_url = pdf_links[0].url
    trace(f"[crawl.seed] chosen_seed_document={seed_document_url}")

    # Discovery strategy order and rationale:
    # 1) Year siblings: cheapest/highest precision when URL has year patterns.
    # 2) Archive links: most likely route to historical full-edition listings.
    # 3) Parent listings: catches directory/index pages when archive links are absent.
    # 4) Site search: only when title exists; useful for homepage inputs.
    # 5) BFS: last-resort expansion to nearby same-domain pages, tightly capped.

    # Strategy 1 — Year-based sibling URLs
    if _enough_links():
        trace(f"[crawl.skip] strategy=year_siblings links={len(all_links)} >= max_links={max_links}")
        await _emit(f"Link cap reached ({len(all_links)}). Skipping year siblings.")
    year_siblings = await find_year_siblings(seed_url) if not _enough_links() else []
    trace(f"[crawl.strategy.year_siblings] count={len(year_siblings)}")
    for sibling_url in year_siblings:
        if sibling_url not in visited:
            await _emit(f"Found year sibling: {sibling_url}")
            try:
                sibling_html = await _fetch_with_js_fallback(sibling_url)
                visited.add(sibling_url)
                pages_crawled += 1
                sibling_links = extract_links(sibling_html, sibling_url, depth=1)
                all_links.extend(sibling_links)
                extra_links += len(sibling_links)
                trace(
                    f"[crawl.strategy.year_siblings] sibling={sibling_url} "
                    f"links_added={len(sibling_links)}"
                )
            except Exception as e:
                logger.warning(f"Failed to fetch sibling {sibling_url}: {e}")
                trace(f"[crawl.strategy.year_siblings] failed sibling={sibling_url} error={e}")

    # Strategy 2 — Follow "previous editions" / archive links
    # We intentionally cap to top archive candidates to avoid broad navigation noise.
    archive_links = find_archive_links(seed_links, seed_url) if not _enough_links() else []
    trace(f"[crawl.strategy.archive] candidates={len(archive_links)}")
    await _emit(f"Found {len(archive_links)} potential archive links")

    for archive_link in archive_links[:3]:
        if _enough_links() or archive_link.url in visited or pages_crawled >= settings.max_pages:
            continue
        try:
            await _emit(f"Following archive link: {archive_link.anchor_text}")
            archive_html = await _fetch_with_js_fallback(archive_link.url)
            visited.add(archive_link.url)
            pages_crawled += 1
            archive_page_links = extract_links(archive_html, archive_link.url, depth=1)
            all_links.extend(archive_page_links)
            extra_links += len(archive_page_links)
            trace(
                f"[crawl.strategy.archive] followed={archive_link.url} "
                f"links_added={len(archive_page_links)} extra_links={extra_links}"
            )
        except Exception as e:
            logger.warning(f"Failed to fetch archive {archive_link.url}: {e}")
            trace(f"[crawl.strategy.archive] failed url={archive_link.url} error={e}")

    # Strategy 3 — Parent path listing
    # Walk up the URL tree and inspect likely listing pages for clustered PDF links.
    parent_pages = await find_parent_listing_pages(seed_url) if not _enough_links() else []
    trace(f"[crawl.strategy.parents] candidates={len(parent_pages)}")
    for parent_url in parent_pages:
        await _emit(f"Checking parent listing: {parent_url}")
        if _enough_links() or parent_url in visited or pages_crawled >= settings.max_pages:
            continue
        try:
            await _emit(f"Found parent listing: {parent_url}")
            parent_html = await _fetch_with_js_fallback(parent_url)
            visited.add(parent_url)
            pages_crawled += 1
            parent_links = extract_links(parent_html, parent_url, depth=1)
            all_links.extend(parent_links)
            extra_links += len(parent_links)
            trace(
                f"[crawl.strategy.parents] followed={parent_url} "
                f"links_added={len(parent_links)} extra_links={extra_links}"
            )
        except Exception as e:
            logger.warning(f"Failed to fetch parent {parent_url}: {e}")
            trace(f"[crawl.strategy.parents] failed url={parent_url} error={e}")

    # Strategy 4 — Site search
    # Only used with a title hint; tries to jump directly to target publication pages.
    if title_hint and not _enough_links():
        search_url = detect_search_form(html, seed_url)
        trace(f"[crawl.strategy.search] search_url={search_url}")
        if search_url:
            await _emit(f"Searching site for: {title_hint}")
            search_results = await search_site(search_url, title_hint, seed_url)
            all_links.extend(search_results)
            extra_links += len(search_results)
            trace(
                f"[crawl.strategy.search] query={title_hint!r} links_added={len(search_results)}"
            )

    # Strategy 5 — BFS on same-domain pages.
    # Applied last because it is the noisiest strategy; kept tightly bounded.
    # We only expand if pages contain PDFs to stay targeted.
    # Cap at 3 BFS pages to keep runtime predictable in take-home constraints.
    MAX_BFS_PAGES = 3
    bfs_visited = 0
    to_visit = [
        l for l in all_links
        if l.link_type == "page"
        and l.url not in visited
        and is_same_domain(l.url, seed_url)
        and l.depth < settings.max_crawl_depth
    ]
    trace(f"[crawl.strategy.bfs] queued_pages={len(to_visit)} max_bfs={MAX_BFS_PAGES}")

    for link in to_visit:
        if _enough_links() or bfs_visited >= MAX_BFS_PAGES or pages_crawled >= settings.max_pages or link.url in visited:
            continue
        try:
            await _emit(f"BFS visiting page: {link.url}")
            link_html = await _fetch_with_js_fallback(link.url)
            visited.add(link.url)
            pages_crawled += 1
            bfs_visited += 1
            new_links = extract_links(link_html, link.url, depth=link.depth + 1)
            # Only add if this page has document links
            doc_links = [l for l in new_links if l.link_type == "pdf"]
            if doc_links:
                all_links.extend(new_links)
                extra_links += len(new_links)
                trace(
                    f"[crawl.strategy.bfs] page={link.url} "
                    f"doc_links={len(doc_links)} all_links_added={len(new_links)} extra_links={extra_links}"
                )
                await _emit(f"Found {len(doc_links)} documents on {link.url}")
            else:
                trace(f"[crawl.strategy.bfs] page={link.url} doc_links=0")
                await _emit(f"No documents found on {link.url}")
        except Exception as e:
            logger.warning(f"Failed BFS crawl of {link.url}: {e}")
            trace(f"[crawl.strategy.bfs] failed page={link.url} error={e}")

    # Deduplicate
    seen: set[str] = set()
    deduped: list[CrawledLink] = []
    for link in all_links:
        if link.url not in seen:
            seen.add(link.url)
            deduped.append(link)

    trace(
        f"[crawl.done] mode=html deduped_links={len(deduped)} pages_crawled={pages_crawled} "
        f"seed_document_url={seed_document_url}"
    )
    await _emit(f"Crawling complete. {len(deduped)} unique links found across {pages_crawled} pages")
    return deduped, seed_document_url
