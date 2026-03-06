"""
Candidate filtering for Sieve (Take-Home: Analogous Document Discovery and Validation).

Assignment requires the prototype to be both comprehensive (retrieving all available
versions) and targeted (not returning irrelevant documents). This module implements
a deterministic pre-filter so we send a manageable, relevance-biased candidate list
to the LLM instead of every crawled link. The real "same report series?" decision
is made later by the analyzer using document content; see candidate_matcher.py.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

from app.models import CrawledLink
from app.utils.trace import trace
from app.utils.url_utils import is_same_domain

# Generic report-like keywords used across many sources (EIA, CBO, NBIM, etc.).
# Kept intentionally broad so the prototype works without per-site config; precision
# comes from the LLM match step.
_REPORT_KEYWORDS = re.compile(
    r"(report|review|outlook|annual|monthly|quarterly|publication|edition|issue|bulletin|survey|analysis|forecast|assessment)",
    re.IGNORECASE,
)

_YEAR_PATTERN = re.compile(r"\b(19|20)\d{2}\b")

# Assignment says "do not rely only on filenames or titles" and to prefer full
# editions. We demote links that look like sub-sections/tables so the LLM sees more
# full-document candidates and fewer section-level PDFs (e.g. EIA table 1.1, 1.2).
_SECTION_PATTERN = re.compile(
    r"(sec\d|section.\d|table.\d|figure.\d|fig.\d|chart.\d|appendix|_\d{1,2}\.pdf$|graph)",
    re.IGNORECASE,
)

# Signals that a link points to a complete edition (assignment: "same publication
# type") rather than a fragment; boosts links that mention archive/previous edition/etc.
_FULL_EDITION_KEYWORDS = re.compile(
    r"(entire.section|full.report|complete|whole|archive|previous.edition)",
    re.IGNORECASE,
)


def _is_likely_sub_section(link: CrawledLink) -> bool:
    """Detect if a link points to an individual table/section rather than a full document."""
    url_path = urlparse(link.url).path.lower()
    # sec1_3.pdf, sec2_14.pdf, sec1_n.pdf etc. are individual tables/sections
    if re.search(r"/sec\d+[_\.][^/]*\.pdf$", url_path):
        return True
    # sec1.pdf, sec2.pdf etc. are section-level (not full doc)
    if re.search(r"/sec\d+\.pdf$", url_path):
        return True
    # Spaghetti charts, flow diagrams, and other supplementary materials
    if re.search(r"(spaghetti|flow|diagram|chart)", url_path):
        return True
    # Table-specific PDFs (table1.pdf, table_3_2.pdf, etc.)
    if re.search(r"table[_\-]?\d", url_path):
        return True
    # Figure-specific PDFs
    if re.search(r"fig(ure)?[_\-]?\d", url_path):
        return True
    # Check anchor text for section/table indicators
    anchor_lower = link.anchor_text.lower()
    if re.search(r"^(table|figure|fig\.|section|sec\.|appendix|chart)\s*\d", anchor_lower):
        return True
    # Context mentions "Table X.Y" or "Section X" patterns
    context_lower = link.context.lower()
    if re.search(r"\[heading:.*table\s+\d", context_lower):
        return True
    return False


def _is_likely_full_edition(link: CrawledLink) -> bool:
    """Detect if a link likely points to a complete/full edition of a document."""
    anchor_lower = link.anchor_text.lower()
    context_lower = link.context.lower()
    url_lower = link.url.lower()

    # "entire section" / "entire report" / "complete" in anchor or context
    if re.search(r"(entire|complete|full)\s+(section|report|document|edition|issue)", anchor_lower + " " + context_lower):
        return True
    # Context heading mentions "entire" (EIA pattern: "PDF (entire section)")
    if "entire" in context_lower:
        return True
    # Naming patterns like "mer_0197.pdf" (Monthly Energy Review) or "aer_2024.pdf"
    if re.search(r"/[a-z]{2,5}_\d{2,4}\.pdf$", url_lower):
        # But not sec_*.pdf patterns
        if not re.search(r"/sec", url_lower):
            return True
    return False


def _url_relevance_score(link: CrawledLink, seed_url: str) -> float:
    score = 0.0
    seed_path = urlparse(seed_url).path.split("/")
    link_path = urlparse(link.url).path.split("/")

    # Shared path segments
    shared = sum(1 for a, b in zip(seed_path, link_path) if a == b and a)
    score += shared * 0.15

    # Is a PDF
    if link.link_type == "pdf":
        score += 0.2

    # Anchor text has report keywords
    if _REPORT_KEYWORDS.search(link.anchor_text):
        score += 0.2

    # URL path has report keywords
    if _REPORT_KEYWORDS.search(link.url):
        score += 0.1

    # Context has report keywords
    if _REPORT_KEYWORDS.search(link.context):
        score += 0.1

    # Contains a year in anchor text or URL
    if _YEAR_PATTERN.search(link.anchor_text) or _YEAR_PATTERN.search(link.url):
        score += 0.1

    # Bonus: full-edition indicators
    combined_text = f"{link.anchor_text} {link.context}"
    if _FULL_EDITION_KEYWORDS.search(combined_text):
        score += 0.3

    # Bonus: URL contains 'archive' (often where full historical editions live)
    if "archive" in link.url.lower():
        score += 0.15

    # Bonus: looks like a full/complete edition
    if _is_likely_full_edition(link):
        score += 0.5

    # Penalty: looks like a sub-section / individual table
    if _is_likely_sub_section(link):
        score -= 0.8

    # Penalty: section-pattern in anchor text or context
    if _SECTION_PATTERN.search(link.anchor_text):
        score -= 0.4

    return max(min(score, 1.0), 0.0)


def _title_match_score(link: CrawledLink, title: str) -> float:
    if not title:
        return 0.0
    title_tokens = set(title.lower().split())
    anchor_tokens = set(link.anchor_text.lower().split())
    context_tokens = set(link.context.lower().split())

    anchor_overlap = len(title_tokens & anchor_tokens) / max(len(title_tokens), 1)
    context_overlap = len(title_tokens & context_tokens) / max(len(title_tokens), 1)

    return max(anchor_overlap, context_overlap * 0.7)


def filter_candidates(
    links: list[CrawledLink],
    seed_url: str,
    title_hint: str | None = None,
    max_candidates: int = 500,
) -> list[CrawledLink]:
    """
    Narrow crawled links to a targeted candidate set (assignment: comprehensive
    but targeted). Same-domain only; score by path similarity, report keywords, and
    optional title hint (assignment: "title-based search with a general link").
    """
    scored: list[tuple[float, CrawledLink]] = []
    domain_filtered = 0

    for link in links:
        if not is_same_domain(link.url, seed_url):
            domain_filtered += 1
            continue

        url_score = _url_relevance_score(link, seed_url)
        title_score = _title_match_score(link, title_hint) if title_hint else 0.0
        total_score = url_score + title_score * 0.5

        if total_score > 0.1:
            scored.append((total_score, link))

    scored.sort(key=lambda x: x[0], reverse=True)
    selected = [link for _, link in scored[:max_candidates]]
    top_preview = ", ".join(
        f"{score:.2f}:{link.url}" for score, link in scored[:5]
    )
    trace(
        f"[filter] links={len(links)} domain_filtered={domain_filtered} "
        f"scored={len(scored)} selected={len(selected)} top5=[{top_preview}]"
    )
    # Log all selected candidates for debugging
    for i, (score, link) in enumerate(scored[:max_candidates]):
        trace(
            f"[filter.selected] [{i}] score={score:.2f} type={link.link_type} "
            f"url={link.url} anchor={link.anchor_text[:60]}"
        )
    return selected
