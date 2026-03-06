"""
Link extraction for Sieve (Take-Home: Analogous Document Discovery).

Parses HTML pages to collect links with anchor text and context. Assignment requires
using "contents of documents it encounters" and not relying only on filenames/titles;
we capture heading and parent context so the LLM can distinguish e.g. a full "PDF
(entire section)" from a "PDF" under "Table 1.3".
"""
from __future__ import annotations

from bs4 import BeautifulSoup

from app.models import CrawledLink
from app.utils.url_utils import is_pdf_url, resolve_url

_IGNORE_EXTENSIONS = {
    ".css", ".js", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico",
    ".woff", ".woff2", ".ttf", ".eot", ".mp3", ".mp4", ".webp",
    ".xml", ".json", ".rss", ".atom",
}

_IGNORE_PATHS = {
    "/privacy", "/terms", "/contact", "/about", "/login", "/signup",
    "/cookie", "/accessibility", "/sitemap",
}


def _should_ignore(url: str) -> bool:
    """Return True if the URL should be excluded from link extraction (assets, nav, etc.)."""
    from urllib.parse import urlparse

    parsed = urlparse(url)
    path_lower = parsed.path.lower()
    for ext in _IGNORE_EXTENSIONS:
        if path_lower.endswith(ext):
            return True
    for ignore in _IGNORE_PATHS:
        if path_lower.startswith(ignore):
            return True
    return False


def extract_links(html: str, base_url: str, depth: int) -> list[CrawledLink]:
    """
    Parse HTML and return all crawlable links with anchor text and context.

    Used on every page we fetch (seed, archive pages, parent listings, search results).
    Each link gets: resolved URL, anchor text, context (nearest heading + parent text),
    and type (pdf/page/other). Context lets the matcher tell full-report links from
    section/table links (e.g. "PDF (entire section)" vs "PDF" under "Table 1.3").
    """
    soup = BeautifulSoup(html, "html.parser")
    links: list[CrawledLink] = []
    seen_urls: set[str] = set()

    for a_tag in soup.find_all("a", href=True):
        href = a_tag["href"].strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue

        url = resolve_url(base_url, href)
        if _should_ignore(url):
            continue

        normalized = url.split("#")[0]
        if normalized in seen_urls:
            continue
        seen_urls.add(normalized)

        anchor_text = a_tag.get_text(strip=True)
        # Rich context for the matcher (assignment: "use contents of documents
        # it encounters"). Distinguishes e.g. "PDF (entire section)" under "Year: 2025"
        # from "PDF" under "Table 1.3" so we don't match section-level PDFs as full editions.
        context_parts: list[str] = []
        prev_heading = a_tag.find_previous(["h1", "h2", "h3", "h4"])
        if prev_heading:
            context_parts.append(f"[heading: {prev_heading.get_text(strip=True)[:100]}]")
        parent = a_tag.parent
        if parent:
            context_parts.append(parent.get_text(strip=True)[:200])
        context = " ".join(context_parts) if context_parts else anchor_text

        if is_pdf_url(url):
            link_type = "pdf"
        elif url.lower().endswith((".doc", ".docx", ".xls", ".xlsx")):
            link_type = "other"
        else:
            link_type = "page"

        links.append(
            CrawledLink(
                url=normalized,
                anchor_text=anchor_text,
                context=context,
                link_type=link_type,
                depth=depth,
            )
        )

    return links


def detect_search_form(html: str, base_url: str) -> str | None:
    """
    Find the site's search form and return the URL it would submit to (does not search).

    Used when the user provides a report title: we need to know where to send the query.
    The crawler passes the returned URL to search_site(), which actually performs the
    request with the title as the query. Returns None if no search form is found.
    """
    soup = BeautifulSoup(html, "html.parser")
    for form in soup.find_all("form"):
        action = form.get("action", "")
        text_inputs = form.find_all("input", {"type": ["text", "search", ""]})
        if text_inputs or "search" in action.lower():
            return resolve_url(base_url, action) if action else None
    for inp in soup.find_all("input", {"type": "search"}):
        form = inp.find_parent("form")
        if form:
            action = form.get("action", "")
            return resolve_url(base_url, action) if action else None
    return None

def is_spa_shell(html: str) -> bool:
    """
    Heuristic: True if the page looks like a client-rendered SPA with little static HTML.

    When True, the crawler falls back to Playwright so we get links that are only
    present after JavaScript runs (e.g. React/Vue apps). Uses body text length and
    presence of root divs (id root/app/__next) or noscript "javascript" message.
    """
    soup = BeautifulSoup(html, "html.parser")
    body = soup.find("body")
    if not body:
        return False
    text = body.get_text(strip=True)
    if len(text) < 200:
        root_div = body.find("div", {"id": ["root", "app", "__next"]})
        if root_div:
            return True
    noscript = soup.find("noscript")
    if noscript and "javascript" in noscript.get_text().lower():
        return True
    return False

