from __future__ import annotations

import re
from urllib.parse import urlparse

from app.models import CandidateMatch, SeriesIdentity
from app.utils.trace import trace

_YEAR_PATTERN = re.compile(r"\b(19|20)\d{2}\b")


def aggregate_results(
    matches: list[CandidateMatch],
    identity: SeriesIdentity,
    min_confidence: float = 0.3,
) -> list[CandidateMatch]:
    """
    Final cleanup/ranking stage after Gemini matching.

    Steps:
    1) Drop low-confidence matches
    2) Dedupe equivalent URLs and keep the strongest match
    3) Backfill missing dates from URL year pattern
    4) Sort newest first, then by confidence
    """
    trace(
        f"[aggregate.start] incoming={len(matches)} min_confidence={min_confidence} "
        f"series={identity.series_name!r}"
    )
    # Filter low confidence
    filtered = [m for m in matches if m.confidence >= min_confidence]
    trace(f"[aggregate.step] after_confidence_filter={len(filtered)}")

    # Deduplicate by normalized URL
    seen: dict[str, CandidateMatch] = {}
    for m in filtered:
        key = _normalize_for_dedup(m.url)
        if key not in seen or m.confidence > seen[key].confidence:
            seen[key] = m
    deduped = list(seen.values())
    trace(f"[aggregate.step] after_dedup={len(deduped)}")

    # Enrich missing dates from URL
    for m in deduped:
        if not m.date:
            year_match = _YEAR_PATTERN.search(m.url)
            if year_match:
                m.date = year_match.group(0)
    with_dates = sum(1 for m in deduped if m.date)
    trace(f"[aggregate.step] with_dates={with_dates} without_dates={len(deduped) - with_dates}")

    # Sort by date descending, then confidence descending
    deduped.sort(key=lambda m: (_sort_date(m.date), m.confidence), reverse=True)
    trace(f"[aggregate.done] final_count={len(deduped)}")

    return deduped


def _normalize_for_dedup(url: str) -> str:
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip("/").lower()


def _sort_date(date: str | None) -> str:
    if not date:
        return "0000"
    return date
