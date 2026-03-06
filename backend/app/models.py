from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel


class DiscoverRequest(BaseModel):
    url: str
    title: Optional[str] = None


class CrawledLink(BaseModel):
    url: str
    anchor_text: str
    context: str
    link_type: Literal["pdf", "page", "other"]
    depth: int


class SeriesIdentity(BaseModel):
    series_name: str
    publisher: str
    document_type: str
    recurrence: str
    key_topics: list[str]
    naming_patterns: list[str]
    date_of_seed: Optional[str] = None


class CandidateMatch(BaseModel):
    url: str
    title: str
    date: Optional[str] = None
    confidence: float
    reasoning: str
    match_method: str


class ProgressEvent(BaseModel):
    stage: str
    message: str
    progress: Optional[float] = None
    partial_results: Optional[list[CandidateMatch]] = None


class DiscoverResponse(BaseModel):
    job_id: str
    seed_url: str
    series_identity: Optional[SeriesIdentity] = None
    results: list[CandidateMatch]
    total_links_found: int
    total_candidates_analyzed: int
