from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse, urlunparse

import tldextract


def extract_domain(url: str) -> str:
    ext = tldextract.extract(url)
    return f"{ext.domain}.{ext.suffix}"


def is_same_domain(url1: str, url2: str) -> bool:
    return extract_domain(url1) == extract_domain(url2)


def resolve_url(base: str, href: str) -> str:
    return urljoin(base, href)


_YEAR_PATTERN = re.compile(r"\b(19|20)\d{2}\b")


def url_contains_year(url: str) -> str | None:
    match = _YEAR_PATTERN.search(urlparse(url).path)
    return match.group(0) if match else None


def replace_year_in_url(url: str, old_year: str, new_year: str) -> str:
    return url.replace(old_year, new_year, 1)


def get_parent_urls(url: str) -> list[str]:
    parsed = urlparse(url)
    path = parsed.path.rstrip("/")
    parents = []
    while "/" in path and path != "":
        path = path.rsplit("/", 1)[0]
        if path:
            parent = urlunparse(parsed._replace(path=path + "/"))
            parents.append(parent)
    return parents


def is_pdf_url(url: str) -> bool:
    return urlparse(url).path.lower().endswith(".pdf")
