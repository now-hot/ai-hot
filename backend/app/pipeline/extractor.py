from __future__ import annotations

import hashlib
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from bs4 import BeautifulSoup

TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "utm_id",
    "ref",
    "ref_src",
    "source",
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
    "spm",
}

_WHITESPACE_RE = re.compile(r"\s+")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def canonicalize_url(raw_url: str, *, preserve_fragment: bool = False) -> str:
    url = (raw_url or "").strip()
    if not url:
        return ""
    parts = urlsplit(url)
    scheme = (parts.scheme or "https").lower()
    netloc = parts.netloc.lower()
    if netloc.endswith(":80") and scheme == "http":
        netloc = netloc[:-3]
    elif netloc.endswith(":443") and scheme == "https":
        netloc = netloc[:-4]

    path = parts.path or "/"
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")

    filtered_query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if k.lower() not in TRACKING_PARAMS and not k.lower().startswith("utm_")
    ]
    filtered_query.sort(key=lambda pair: pair[0])
    query = urlencode(filtered_query)

    fragment = parts.fragment if preserve_fragment else ""
    return urlunsplit((scheme, netloc, path, query, fragment))


def clean_html_to_excerpt(raw_text: str | None, max_chars: int = 560) -> str:
    if not raw_text:
        return ""
    text = raw_text.strip()
    if "<" in text and ">" in text:
        soup = BeautifulSoup(text, "html.parser")
        for tag in soup(["script", "style", "noscript", "iframe", "nav", "footer"]):
            tag.decompose()
        text = soup.get_text(" ", strip=True)
    text = _WHITESPACE_RE.sub(" ", text).strip()
    if len(text) > max_chars:
        text = text[: max_chars - 1].rstrip() + "…"
    return text


def extract_webpage_summary(html: str, max_chars: int = 560) -> tuple[str, str | None]:
    """Extract a clean short excerpt and optional meta title from HTML."""
    soup = BeautifulSoup(html, "html.parser")

    # Prefer explicit meta description first for clean copyright-safe summary
    meta_desc = ""
    for selector in (
        ("meta", {"property": "og:description"}),
        ("meta", {"name": "description"}),
        ("meta", {"name": "twitter:description"}),
    ):
        tag = soup.find(*selector)
        if tag and tag.get("content"):
            meta_desc = str(tag.get("content")).strip()
            if len(meta_desc) >= 40:
                break

    meta_title = None
    og_title = soup.find("meta", {"property": "og:title"})
    if og_title and og_title.get("content"):
        meta_title = str(og_title.get("content")).strip()
    elif soup.title and soup.title.string:
        meta_title = soup.title.string.strip()

    if meta_desc:
        return clean_html_to_excerpt(meta_desc, max_chars=max_chars), meta_title

    # Optional trafilatura fallback if installed
    try:
        import trafilatura  # type: ignore

        extracted = trafilatura.extract(html, include_comments=False, include_tables=False)
        if extracted:
            return clean_html_to_excerpt(extracted, max_chars=max_chars), meta_title
    except Exception:
        pass

    # Clean paragraph fallback
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside"]):
        tag.decompose()
    paragraphs = [p.get_text(" ", strip=True) for p in soup.find_all("p")]
    long_paragraphs = [p for p in paragraphs if len(p) >= 35]
    combined = " ".join(long_paragraphs[:3]) if long_paragraphs else soup.get_text(" ", strip=True)
    return clean_html_to_excerpt(combined, max_chars=max_chars), meta_title


def detect_language(text: str) -> str:
    if not text:
        return "en"
    cjk_count = len(_CJK_RE.findall(text))
    if cjk_count >= 6 or (len(text) > 0 and cjk_count / max(len(text), 1) > 0.15):
        return "zh"
    return "en"


def compute_content_hash(title: str, canonical_url: str) -> str:
    norm_title = _WHITESPACE_RE.sub(" ", (title or "").strip().lower())
    host = urlsplit(canonical_url).netloc.lower()
    payload = f"{host}|{norm_title}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()
