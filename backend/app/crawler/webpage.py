from __future__ import annotations

import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from app.crawler.base import CrawledEntry, CrawlResult, build_http_client, format_crawler_error, parse_datetime_utc
from app.crawler.security import safe_http_get
from app.models import Source
from app.pipeline.extractor import canonicalize_url, clean_html_to_excerpt, extract_webpage_summary

_MONTHS = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
_DATE_HINT_RE = re.compile(
    rf"\b{_MONTHS}\s+\d{{1,2}},\s+20\d{{2}}\b"
    rf"|\b\d{{1,2}}\s+{_MONTHS}\s+20\d{{2}}\b"
    rf"|\b{_MONTHS}\s+20\d{{2}}\b"
    r"|\b20\d{2}-\d{2}-\d{2}\b",
    re.I,
)
_JSONLD_DATE_RE = re.compile(r'"date(?:Published|Created|Modified)"\s*:\s*"([^"]+)"', re.I)
_URL_YYMMDD_RE = re.compile(r"news(\d{2})(\d{2})(\d{2})\b", re.I)
_LOC_RE = re.compile(r"<loc>\s*(.*?)\s*</loc>", re.I)

_NAV_TITLES = {
    "announcements",
    "announcement",
    "news",
    "newsroom",
    "blog",
    "research",
    "product",
    "products",
    "company",
    "policy",
    "press",
    "overview",
    "see all",
    "read more",
    "learn more",
    "all news",
    "featured",
}


def _date_hint_from_url(url: str) -> str | None:
    m = _URL_YYMMDD_RE.search(url)
    if m:
        yy, mm, dd = m.groups()
        return f"20{yy}-{mm}-{dd}"
    iso = re.search(r"(20\d{2})[-/](\d{2})[-/](\d{2})", url)
    if iso:
        return f"{iso.group(1)}-{iso.group(2)}-{iso.group(3)}"
    return None


def _extract_html_published_date(html: str) -> str | None:
    # 1. JSON-LD datePublished is very reliable on modern Next.js newsrooms (Anthropic, xAI, OpenAI)
    m_json = _JSONLD_DATE_RE.search(html)
    if m_json:
        return m_json.group(1).strip()

    soup = BeautifulSoup(html, "html.parser")
    for selector in (
        ("meta", {"property": "article:published_time"}),
        ("meta", {"name": "publish_date"}),
        ("meta", {"name": "date"}),
        ("meta", {"property": "og:updated_time"}),
    ):
        tag = soup.find(*selector)
        if tag and tag.get("content"):
            return str(tag.get("content")).strip()
    time_tag = soup.find("time", attrs={"datetime": True})
    if time_tag and time_tag.get("datetime"):
        return str(time_tag.get("datetime")).strip()
    if time_tag:
        t_txt = time_tag.get_text(" ", strip=True)
        if _DATE_HINT_RE.search(t_txt):
            return _DATE_HINT_RE.search(t_txt).group(0)  # type: ignore[union-attr]

    # 2. Look inside top of article/main body for visible publish date
    main_el = soup.find("article") or soup.find("main") or soup.body
    if main_el:
        head_text = " ".join(main_el.get_text(" ", strip=True).split())[:800]
        m_vis = _DATE_HINT_RE.search(head_text)
        if m_vis:
            return m_vis.group(0)
    return None


async def fetch_webpage_newsroom(source: Source, known_urls: set[str] | None = None) -> CrawlResult:
    """Monitor official newsroom listing pages or XML sitemaps (e.g. Anthropic, DeepSeek, xAI)."""
    headers: dict[str, str] = {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }
    if source.etag:
        headers["If-None-Match"] = source.etag
    if source.last_modified:
        headers["If-Modified-Since"] = source.last_modified

    cfg = source.config_json or {}
    link_pattern = str(cfg.get("link_pattern") or "/news/")
    max_items = int(cfg.get("max_items", 10))
    max_detail_fetches = int(cfg.get("max_detail_fetches", 8))
    known = known_urls or set()

    try:
        async with build_http_client(headers) as client:
            resp = await safe_http_get(client, source.url)
            if resp.status_code == 304:
                return CrawlResult(
                    status="not_modified",
                    etag=resp.headers.get("etag") or source.etag,
                    last_modified=resp.headers.get("last-modified") or source.last_modified,
                )
            if resp.status_code >= 400:
                return CrawlResult(status="error", error=f"Webpage HTTP {resp.status_code}")

            body_text = resp.text
            is_sitemap = source.url.lower().endswith(".xml") or "<urlset" in body_text[:600].lower()

            candidates: list[tuple[str, str, str | None]] = []
            seen_hrefs: set[str] = set()

            if is_sitemap:
                raw_locs = _LOC_RE.findall(body_text)
                matched_locs: list[str] = []
                for raw_loc in raw_locs:
                    full_url = canonicalize_url(raw_loc)
                    if not full_url or full_url in seen_hrefs:
                        continue
                    if link_pattern and link_pattern not in urlsplit(full_url).path:
                        continue
                    seen_hrefs.add(full_url)
                    matched_locs.append(full_url)
                matched_locs.sort(reverse=True)
                for full_url in matched_locs[:max_items]:
                    slug_title = urlsplit(full_url).path.rstrip("/").split("/")[-1].replace("-", " ").strip()
                    candidates.append((full_url, f"{source.name}: {slug_title}", _date_hint_from_url(full_url)))
            else:
                soup = BeautifulSoup(body_text, "html.parser")
                base_host = urlsplit(str(resp.url)).netloc.lower()

                for a in soup.find_all("a", href=True):
                    href = str(a["href"]).strip()
                    if not href or href.startswith("#") or href.startswith("mailto:") or href.startswith("javascript:"):
                        continue
                    full_url = canonicalize_url(urljoin(str(resp.url), href))
                    parsed = urlsplit(full_url)
                    if parsed.netloc.lower() != base_host:
                        continue
                    if link_pattern and link_pattern not in parsed.path:
                        continue
                    # Skip category/section hub links like /news/announcements or /news/
                    path_segments = [seg for seg in parsed.path.split("/") if seg]
                    if len(path_segments) < 2 or path_segments[-1].lower() in _NAV_TITLES:
                        continue
                    if full_url == canonicalize_url(str(resp.url)) or full_url in seen_hrefs:
                        continue

                    raw_text = " ".join(a.get_text(" ", strip=True).split())
                    if len(raw_text) < 14 or raw_text.lower() in _NAV_TITLES:
                        continue

                    # Check both anchor text and immediate parent container for date hint
                    parent_text = " ".join(a.parent.get_text(" ", strip=True).split())[:300] if a.parent else ""
                    date_match = _DATE_HINT_RE.search(raw_text) or _DATE_HINT_RE.search(parent_text)
                    date_hint = date_match.group(0) if date_match else _date_hint_from_url(full_url)
                    title = raw_text
                    if date_match and date_match.group(0) in raw_text:
                        cleaned = raw_text.replace(date_match.group(0), "").strip(" ·-|•")
                        if len(cleaned) >= 10:
                            title = cleaned

                    if title.lower() in _NAV_TITLES:
                        continue

                    seen_hrefs.add(full_url)
                    candidates.append((full_url, title[:400], date_hint))
                    if len(candidates) >= max_items:
                        break

            entries: list[CrawledEntry] = []
            detail_fetches = 0
            for full_url, title, date_hint in candidates:
                excerpt = ""
                final_title = title
                final_date_hint = date_hint

                if full_url not in known and detail_fetches < max_detail_fetches:
                    detail_fetches += 1
                    try:
                        dresp = await safe_http_get(client, full_url)
                        if dresp.status_code < 400 and "html" in (dresp.headers.get("content-type") or "").lower():
                            extracted_excerpt, meta_title = extract_webpage_summary(dresp.text, max_chars=560)
                            excerpt = extracted_excerpt
                            if meta_title and len(meta_title) >= 10 and (is_sitemap or len(title) > 120):
                                final_title = meta_title[:400]
                            if not final_date_hint:
                                final_date_hint = _extract_html_published_date(dresp.text)
                    except Exception:
                        pass

                # Never pretend undated archive/hub pages were published "just now"
                if not final_date_hint:
                    continue

                entries.append(
                    CrawledEntry(
                        external_id=full_url,
                        url=full_url,
                        title=clean_html_to_excerpt(final_title, max_chars=260),
                        excerpt=excerpt,
                        published_at=parse_datetime_utc(final_date_hint),
                        language=source.language,
                    )
                )

            return CrawlResult(
                status="ok",
                entries=entries,
                etag=resp.headers.get("etag"),
                last_modified=resp.headers.get("last-modified"),
            )
    except Exception as exc:
        return CrawlResult(status="error", error=f"Webpage monitor error: {format_crawler_error(exc)}")
