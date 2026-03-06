"""
Seed document analysis for Sieve (Take-Home: Analogous Document Discovery and Validation).

Assignment: "use both the title and the contents of documents it encounters to determine
which ones match the intended report type." We analyze one representative document (the
seed PDF or page) to extract SeriesIdentity so we can ask "same report series?" for
every candidate. Assignment also recommends Gemini Document Understanding for PDF analysis.
"""
from __future__ import annotations

import logging

from app.analyzer.gemini_client import GeminiClient, parse_json_response
from app.analyzer.prompts import (
    SEED_ANALYSIS_PROMPT,
    SEED_CONTEXT_NO_TITLE,
    SEED_CONTEXT_PAGE,
    SEED_CONTEXT_WITH_TITLE,
)
from app.models import SeriesIdentity
from app.utils.http_client import download_bytes
from app.utils.pdf_utils import extract_text_from_pdf
from app.utils.trace import trace

logger = logging.getLogger(__name__)


async def analyze_seed(
    gemini: GeminiClient,
    seed_url: str,
    seed_pdf_url: str | None,
    page_html: str | None,
    title_hint: str | None,
) -> SeriesIdentity:
    """
    Build the SeriesIdentity fingerprint used by the matching stage.

    Decision order:
    1) If we have a seed PDF, prefer local text extraction (cheaper/faster tokens)
    2) Fallback to direct PDF Gemini understanding
    3) Fallback to page HTML text
    4) Last-resort URL/title-only context
    """
    trace(
        f"[seed.start] seed_url={seed_url} seed_pdf_url={seed_pdf_url} "
        f"has_page_html={bool(page_html)} title_hint={title_hint!r}"
    )
    if seed_pdf_url:
        # Prefer text extraction + text prompt to reduce token/rate-limit cost;
        # fall back to sending PDF bytes to Gemini when extraction fails or is empty.
        try:
            pdf_bytes = await download_bytes(seed_pdf_url)
            text = extract_text_from_pdf(pdf_bytes, max_pages=5)
            if text.strip():
                trace("[seed.path] using=pdf_text_extraction")
                return await _analyze_from_text(gemini, seed_url, text, title_hint)
            trace("[seed.path] pdf_text_extraction_empty=true")
        except Exception as e:
            logger.warning(f"Text-first PDF analysis failed, trying direct PDF mode: {e}")
            trace(f"[seed.path] pdf_text_extraction_failed error={e}")

        # Fallback to direct PDF analysis if text extraction is unavailable/poor.
        try:
            pdf_bytes = await download_bytes(seed_pdf_url)
            title_ctx = f'A title hint was provided: "{title_hint}"' if title_hint else ""
            context = f"Document URL: {seed_pdf_url}\n{title_ctx}"
            prompt = SEED_ANALYSIS_PROMPT.format(context=context)
            response = await gemini.analyze_pdf_bytes(pdf_bytes, prompt)
            data = parse_json_response(response)
            trace("[seed.path] using=direct_pdf_gemini")
            return SeriesIdentity(**data)
        except Exception as e:
            logger.warning(f"PDF analysis failed, falling back to text: {e}")
            trace(f"[seed.path] direct_pdf_failed error={e}")
            # Fallback: extract text and use text-only analysis
            try:
                pdf_bytes = await download_bytes(seed_pdf_url)
                text = extract_text_from_pdf(pdf_bytes, max_pages=5)
                trace("[seed.path] using=pdf_text_fallback_retry")
                return await _analyze_from_text(gemini, seed_url, text, title_hint)
            except Exception as e2:
                logger.warning(f"Text extraction also failed: {e2}")
                trace(f"[seed.path] pdf_text_fallback_failed error={e2}")

    if page_html:
        # For non-PDF seed URLs, classify using visible page content.
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(page_html, "html.parser")
        page_text = soup.get_text(strip=True)[:3000]

        title_ctx = f'Title hint: "{title_hint}"' if title_hint else ""
        context = SEED_CONTEXT_PAGE.format(
            url=seed_url, title_context=title_ctx, page_text=page_text
        )
        prompt = SEED_ANALYSIS_PROMPT.format(context=context)
        response = await gemini.analyze_text(prompt)
        data = parse_json_response(response)
        trace("[seed.path] using=page_html_text")
        return SeriesIdentity(**data)

    # Minimal fallback when PDF/page content is unavailable.
    if title_hint:
        context = SEED_CONTEXT_WITH_TITLE.format(url=seed_url, title=title_hint)
    else:
        context = SEED_CONTEXT_NO_TITLE.format(url=seed_url)
    prompt = SEED_ANALYSIS_PROMPT.format(context=context)
    response = await gemini.analyze_text(prompt)
    data = parse_json_response(response)
    trace("[seed.path] using=minimal_url_title_context")
    return SeriesIdentity(**data)


async def _analyze_from_text(
    gemini: GeminiClient,
    url: str,
    text: str,
    title_hint: str | None,
) -> SeriesIdentity:
    title_ctx = f'Title hint: "{title_hint}"' if title_hint else ""
    context = f"Document URL: {url}\n{title_ctx}\n\nDocument text (first 3000 chars):\n{text[:3000]}"
    prompt = SEED_ANALYSIS_PROMPT.format(context=context)
    response = await gemini.analyze_text(prompt)
    data = parse_json_response(response)
    trace(
        f"[seed.text_analysis] text_chars={len(text)} "
        f"title_hint={title_hint!r}"
    )
    return SeriesIdentity(**data)
