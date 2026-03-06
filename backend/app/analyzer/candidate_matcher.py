from __future__ import annotations

import logging
from typing import Callable, Optional

from app.analyzer.gemini_client import GeminiClient, parse_json_response
from app.analyzer.prompts import BATCH_MATCH_PROMPT
from app.models import CandidateMatch, CrawledLink, ProgressEvent, SeriesIdentity
from app.utils.trace import trace

logger = logging.getLogger(__name__)

BATCH_SIZE = 10
_STRICT_JSON_SUFFIX = (
    "\n\nIMPORTANT: Respond with ONLY a valid JSON array."
    " No prose, no markdown, no code fences."
)

async def match_candidates(
    gemini: GeminiClient,
    candidates: list[CrawledLink],
    identity: SeriesIdentity,
    on_progress: Optional[Callable] = None,
) -> list[CandidateMatch]:
    """
    Text-only matching in batches. Keeps logic deterministic and interview-friendly.

    We intentionally avoid pattern-propagation heuristics and deep PDF second-pass
    here; this stage is a direct "ask Gemini about these candidates" loop.
    """
    results: list[CandidateMatch] = []
    num_batches = (len(candidates) + BATCH_SIZE - 1) // BATCH_SIZE
    trace(
        f"[match.start] candidates={len(candidates)} batches={num_batches} "
        f"series={identity.series_name!r}"
    )

    for i in range(0, len(candidates), BATCH_SIZE):
        batch = candidates[i : i + BATCH_SIZE]
        batch_num = i // BATCH_SIZE + 1
        trace(f"[match.batch] batch={batch_num}/{num_batches} size={len(batch)}")
        if on_progress:
            await on_progress(
                ProgressEvent(
                    stage="matching",
                    message=f"Analyzing batch {batch_num} of {num_batches}...",
                    progress=0.5 + 0.4 * (i / max(len(candidates), 1)),
                    partial_results=results[:],
                )
            )
        batch_results = await _batch_match(gemini, batch, identity)
        trace(
            f"[match.batch] batch={batch_num}/{num_batches} "
            f"accepted={len(batch_results)} cumulative={len(results) + len(batch_results)}"
        )
        results.extend(batch_results)

    trace(f"[match.done] total_matches={len(results)}")
    return results


async def _batch_match(
    gemini: GeminiClient,
    batch: list[CrawledLink],
    identity: SeriesIdentity,
) -> list[CandidateMatch]:
    # Each candidate is represented by URL + anchor text + surrounding context.
    # This keeps matching fast (no PDF download in this stage) while still giving
    # Gemini enough semantic clues to distinguish full editions vs sections/tables.
    candidates_text = "\n".join(
        f"[{i}] URL: {link.url}\n    Link text: {link.anchor_text}\n    Context: {link.context[:250]}"
        for i, link in enumerate(batch)
    )

    prompt = BATCH_MATCH_PROMPT.format(
        series_name=identity.series_name,
        publisher=identity.publisher,
        document_type=identity.document_type,
        recurrence=identity.recurrence,
        key_topics=", ".join(identity.key_topics),
        naming_patterns=", ".join(identity.naming_patterns),
        candidates=candidates_text,
    )

    try:
        trace(
            f"[match.batch.llm] prompt_chars={len(prompt)} "
            f"candidate_lines={len(batch)}"
        )
        # Log actual candidate URLs being sent so we can debug filtering issues
        for ci, cl in enumerate(batch):
            trace(f"[match.batch.candidate] [{ci}] url={cl.url} anchor={cl.anchor_text[:80]}")

        response = await gemini.analyze_text(prompt)
        trace(f"[match.batch.llm] raw_response_chars={len(response)}")
        trace(f"[match.batch.llm] raw_response_preview={response[:500]}")

        try:
            parsed = parse_json_response(response)
        except Exception as parse_err:
            # Recovery pass for models that occasionally wrap JSON in extra prose.
            trace(f"[match.batch.llm] parse_failed=true error={parse_err} retrying_with_strict_suffix=true")
            response = await gemini.analyze_text(prompt + _STRICT_JSON_SUFFIX)
            trace(f"[match.batch.llm] retry_response_preview={response[:500]}")
            parsed = parse_json_response(response)

        # Gemini sometimes returns either:
        # - a raw JSON array (expected), or
        # - a dict wrapper containing the array under a key.
        if isinstance(parsed, dict):
            # Try common wrapper keys
            items = (
                parsed.get("results")
                or parsed.get("candidates")
                or parsed.get("matches")
                or parsed.get("data")
                or []
            )
            # If it's a single-item dict with a list value, use that
            if not items and len(parsed) == 1:
                val = next(iter(parsed.values()))
                if isinstance(val, list):
                    items = val
        elif isinstance(parsed, list):
            items = parsed
        else:
            items = []

        results = []
        for item in items:
            if not isinstance(item, dict):
                continue
            # "index" maps the model decision back to the candidate in this batch.
            idx = item.get("index", 0)
            is_match = item.get("is_match", False)
            title = item.get("title") or batch[idx].anchor_text if idx < len(batch) else "Unknown"
            trace(
                f"[match.batch.item] idx={idx} is_match={is_match} "
                f"confidence={item.get('confidence', 'N/A')} "
                f"title={str(title)[:60]}"
            )
            if idx < len(batch) and is_match:
                results.append(
                    CandidateMatch(
                        url=batch[idx].url,
                        title=title,
                        date=item.get("date"),
                        confidence=item.get("confidence", 0.5),
                        reasoning=item.get("reasoning", ""),
                        match_method="gemini_batch",
                    )
                )
        trace(
            f"[match.batch.llm] parsed_type={type(parsed).__name__} "
            f"items={len(items)} accepted={len(results)}"
        )
        return results
    except Exception as e:
        logger.error(f"Batch match failed: {e}", exc_info=True)
        trace(f"[match.batch.llm] FAILED error_type={type(e).__name__} error={e}")
        return []
