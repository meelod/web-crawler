from __future__ import annotations

import asyncio
import logging
from uuid import uuid4

from app.aggregator.aggregator import aggregate_results
from app.analyzer.candidate_matcher import match_candidates
from app.analyzer.gemini_client import GeminiClient
from app.analyzer.seed_analyzer import analyze_seed
from app.config import settings
from app.crawler.crawler import crawl
from app.crawler.filters import filter_candidates
from app.models import (
    DiscoverRequest,
    DiscoverResponse,
    ProgressEvent,
)
from app.utils.http_client import fetch_page
from app.utils.trace import trace
from app.utils.url_utils import is_pdf_url

logger = logging.getLogger(__name__)


async def run_discovery(
    request: DiscoverRequest,
    event_queue: asyncio.Queue[ProgressEvent],
) -> DiscoverResponse:
    """
    Main 5-stage pipeline entry point:
    1) Crawl raw links from source pages
    2) Filter to top likely candidates
    3) Analyze one seed document/page to build series identity
    4) Match candidates against that identity with Gemini
    5) Aggregate/dedupe/rank final results
    """
    job_id = str(uuid4())
    gemini = GeminiClient()
    trace(f"[pipeline.start] job_id={job_id} seed={request.url} title={request.title!r}")

    async def emit(event: ProgressEvent) -> None:
        # All progress updates flow through this queue to the SSE stream endpoint.
        await event_queue.put(event)
        logger.info("[%s] %s", event.stage, event.message)
        trace(f"[pipeline.event] stage={event.stage} progress={event.progress} msg={event.message}")

    try:
        # Stage 1: Crawl
        # Purpose: be comprehensive; gather as many plausible links as possible.
        await emit(ProgressEvent(stage="crawling", message="Starting discovery...", progress=0.0))
        all_links, seed_doc_url = await crawl(
            seed_url=request.url,
            title_hint=request.title,
            on_progress=emit,
        )
        trace(
            f"[pipeline.crawl] links={len(all_links)} seed_doc_url={seed_doc_url}"
        )

        total_links = len(all_links)

        # Stage 2: Filter
        # Purpose: be targeted; trim large crawl output to a bounded candidate set.
        await emit(ProgressEvent(
            stage="filtering",
            message=f"Filtering {total_links} links...",
            progress=0.3,
        ))
        candidates = filter_candidates(
            all_links,
            seed_url=request.url,
            title_hint=request.title,
            max_candidates=settings.max_candidates,
        )
        trace(f"[pipeline.filter] candidates={len(candidates)} from_links={total_links}")
        await emit(ProgressEvent(
            stage="filtering",
            message=f"Narrowed to {len(candidates)} candidates",
            progress=0.4,
        ))

        # Stage 3: Analyze seed
        # Purpose: infer what the recurring series is, so matching is semantic not keyword-only.
        await emit(ProgressEvent(
            stage="analyzing_seed",
            message="Analyzing seed document to identify the series...",
            progress=0.4,
        ))

        page_html = None
        if not is_pdf_url(request.url):
            try:
                page_html, _ = await fetch_page(request.url)
            except Exception:
                pass

        identity = await analyze_seed(
            gemini=gemini,
            seed_url=request.url,
            seed_pdf_url=seed_doc_url,
            page_html=page_html,
            title_hint=request.title,
        )
        trace(
            f"[pipeline.seed] series={identity.series_name!r} "
            f"publisher={identity.publisher!r} recurrence={identity.recurrence!r}"
        )

        await emit(ProgressEvent(
            stage="analyzing_seed",
            message=f"Identified series: {identity.series_name} ({identity.recurrence})",
            progress=0.5,
        ))

        # Stage 4: Match candidates
        # Purpose: ask Gemini which candidates are complete editions of the same series.
        if not candidates:
            await emit(ProgressEvent(
                stage="complete",
                message="No candidates found to match",
                progress=1.0,
                partial_results=[],
            ))
            return DiscoverResponse(
                job_id=job_id,
                seed_url=request.url,
                series_identity=identity,
                results=[],
                total_links_found=total_links,
                total_candidates_analyzed=0,
            )

        matches = await match_candidates(
            gemini=gemini,
            candidates=candidates,
            identity=identity,
            on_progress=emit,
        )
        trace(f"[pipeline.match] raw_matches={len(matches)}")

        # Stage 5: Aggregate
        # Purpose: remove low-confidence/noisy output and produce interview-friendly final ranking.
        await emit(ProgressEvent(
            stage="aggregating",
            message="Ranking and deduplicating results...",
            progress=0.9,
        ))
        results = aggregate_results(matches, identity)
        trace(f"[pipeline.aggregate] final_results={len(results)}")

        # Complete
        await emit(ProgressEvent(
            stage="complete",
            message=f"Found {len(results)} matching documents",
            progress=1.0,
            partial_results=results,
        ))

        return DiscoverResponse(
            job_id=job_id,
            seed_url=request.url,
            series_identity=identity,
            results=results,
            total_links_found=total_links,
            total_candidates_analyzed=len(candidates),
        )

    except Exception as e:
        logger.exception("Discovery pipeline failed")
        trace(f"[pipeline.error] {e}")
        await emit(ProgressEvent(stage="error", message=str(e)))
        raise
