from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import date, datetime, time, timezone
from urllib.parse import quote, urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup, Tag

from app.crawler.base import CrawledEntry, CrawlResult, build_http_client
from app.crawler.security import UnsafeUrlError, safe_http_get
from app.database import utc_now
from app.models import Source

_MONTH_NAMES = "January February March April May June July August September October November December"
_MONTHS = {name[:3].lower(): i for i, name in enumerate(_MONTH_NAMES.split(), 1)}
_MONTH_PATTERN = "|".join(f"{name}|{name[:3]}" for name in _MONTH_NAMES.split())
_ENGLISH_DAY = re.compile(rf"\b({_MONTH_PATTERN})\.?\s+(\d{{1,2}})(?:,?\s+(20\d{{2}}))?\b", re.I)
_ISO_DAY = re.compile(r"\b(20\d{2}-\d{2}-\d{2})(?=\b|T)")
_YEAR = re.compile(r"\b(20\d{2})\b")
_HEADING = re.compile(r"^ {0,3}(#{2,3})\s+(.+?)\s*$")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_ANTHROPIC_PATH = re.compile(r"^/(?:news/.+|research/.+|features/.+|institute/.+|claude-[^/]+/?$)")
_GROK_MONTH = re.compile(rf"^({_MONTH_PATTERN})(?:-(20\d{{2}}))?$", re.I)
_MARKDOWN_FORMATS = {"openai_md", "gemini_md", "agent_md"}


def _day(text: str, fallback_year: int | None = None) -> date | None:
    iso = _ISO_DAY.search(text)
    try:
        if iso:
            return date.fromisoformat(iso[1])
        match = _ENGLISH_DAY.search(text)
        if match and (match[3] or fallback_year):
            return date(int(match[3] or fallback_year), _MONTHS[match[1][:3].lower()], int(match[2]))
    except ValueError:
        return None
    return None


def _entry(
    title: str,
    url: str,
    published: date,
    *,
    key: str | None = None,
    inferred: bool = False,
) -> CrawledEntry:
    return CrawledEntry(
        title=" ".join(title.split())[:500],
        url=url,
        external_id=(key or url)[:512],
        published_at=datetime.combine(published, time.min, tzinfo=timezone.utc),
        language="en",
        raw_metrics={"published_precision": "inferred_day" if inferred else "day"},
    )


def _markdown_sections(document: str) -> Iterator[tuple[int, str, str]]:
    heading = None
    body: list[str] = []
    fence = ""
    for line in document.splitlines():
        marker = _FENCE.match(line)
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2].strip():
                fence = ""
            continue
        if marker:
            fence = marker[1]
            continue
        if match := _HEADING.match(line):
            if heading:
                yield len(heading[1]), heading[2], "\n".join(body).strip()
            heading = match
            body = []
        elif heading:
            body.append(line)
    if heading:
        yield len(heading[1]), heading[2], "\n".join(body).strip()


def _text_fragment(url: str, text: str) -> str:
    # Hyphens, commas and ampersands have structural meaning in text directives.
    return url + "#:~:text=" + quote(text, safe="").replace("-", "%2D")


def _openai_updates(document: str, url: str) -> Iterator[CrawledEntry]:
    by_day: dict[date, tuple[str, str]] = {}
    year = None
    for level, title, content in _markdown_sections(document):
        if level == 2:
            match = _YEAR.search(title)
            year = int(match[1]) if match else None
        elif level == 3 and content and (day := _day(title, year)):
            by_day.setdefault(day, (title, content))
    for day, (heading, content) in by_day.items():
        visible = re.sub(r"!?\[([^]]*)\]\([^)]*\)", r"\1", content.splitlines()[0])
        visible = " ".join(visible.strip(" -*>`").split()[:10]).strip()
        target = visible if len(visible) >= 20 else heading
        yield _entry(f"OpenAI API updates for {day}", _text_fragment(url, target[:100]), day, key=day.isoformat())


def _gemini_updates(document: str, url: str) -> Iterator[CrawledEntry]:
    for level, heading, content in _markdown_sections(document):
        title = re.split(r"\s*<|\s*\{#", heading, maxsplit=1)[0].strip()
        if level != 2 or not content or not (day := _day(title)):
            continue
        anchor = re.search(r"""\bid=["']([A-Za-z0-9_.:-]+)["']|\{#([A-Za-z0-9_.:-]+)\}""", heading)
        link = url + "#" + (anchor[1] or anchor[2]) if anchor else _text_fragment(url, title)
        yield _entry(f"Gemini API updates for {day}", link, day, key=day.isoformat())


def _agent_updates(document: str, url: str) -> Iterator[CrawledEntry]:
    for level, heading, content in _markdown_sections(document):
        match = re.fullmatch(r"(\d+(?:\.\d+)+) \((20\d{2}-\d{2}-\d{2})\)", heading)
        if level == 2 and content and match and (day := _day(match[2])):
            yield _entry(f"Grok Agent SDK {match[1]}", _text_fragment(url, heading), day, key=match[1])


def _anthropic_news(doc: BeautifulSoup, url: str) -> Iterator[CrawledEntry]:
    host = urlsplit(url).netloc
    for tag in doc.find_all("time"):
        published = _day(str(tag.get("datetime", ""))) or _day(tag.get_text(" ", strip=True))
        if published is None:
            continue
        for card in tag.parents:
            if card.name in ("html", "body", "main") or len(card.find_all("time", limit=2)) != 1:
                break
            for link in card.select("a[href]:has(h2, h3, h4)"):
                item_url = urljoin(url, str(link["href"]))
                parts = urlsplit(item_url)
                if parts.scheme == "https" and parts.netloc == host and _ANTHROPIC_PATH.match(parts.path):
                    title = link.find(["h2", "h3", "h4"]).get_text(" ", strip=True)
                    yield _entry(title, item_url, published)
                    break
            else:
                continue
            break


def _xai_news(doc: BeautifulSoup, url: str) -> Iterator[CrawledEntry]:
    for link in doc.select('a[href^="/news/"][data-track]'):
        track = link["data-track"]
        if track == "news.previous":
            children = link.find_all(recursive=False, limit=2)
            if len(children) < 2:
                continue
            published = _day(children[0].get_text(" ", strip=True))
            title = children[1].get_text(" ", strip=True)
        elif track in ("news.next", "news.featured") and link.parent and link.parent.parent:
            published = _day(link.parent.parent.get_text(" ", strip=True))
            title = link.get_text(" ", strip=True).removeprefix("Read post:").strip()
        else:
            continue
        if published:
            yield _entry(title, urljoin(url, str(link["href"])), published)


def _grok_updates(doc: BeautifulSoup, url: str) -> Iterator[CrawledEntry]:
    groups: list[tuple[re.Match[str], list[Tag]]] = []
    current: list[Tag] | None = None
    for heading in doc.select("h2, h3[id]"):
        if heading.name == "h2":
            match = _GROK_MONTH.fullmatch(str(heading.get("id", "")))
            current = None
            if match:
                current = []
                groups.append((match, current))
        elif current is not None:
            current.append(heading)
    year = month = None
    for match, headings in reversed(groups):
        next_month = _MONTHS[match[1][:3].lower()]
        inferred = match[2] is None
        if match[2]:
            year = int(match[2])
        elif year and month and next_month < month:
            year += 1
        month = next_month
        if year is None:
            continue
        for heading in headings:
            box = heading.parent.parent if heading.parent else None
            side = box.find_previous_sibling() if box else None
            date_label = side.get_text(" ", strip=True) if side else ""
            exact = _day(date_label)
            published = exact or _day(date_label, year)
            if published and published.month == month and published.year == year:
                link = url + "#" + quote(str(heading["id"]), safe="-_.:")
                yield _entry(heading.get_text(" ", strip=True), link, published, inferred=inferred and not exact)


_PARSERS = {
    "openai_md": _openai_updates,
    "gemini_md": _gemini_updates,
    "agent_md": _agent_updates,
    "anthropic_html": _anthropic_news,
    "xai_html": _xai_news,
    "grok_html": _grok_updates,
}


async def fetch_official_source(source: Source) -> CrawlResult:
    config = source.config_json or {}
    kind = config.get("format")
    parser = _PARSERS.get(kind) if isinstance(kind, str) else None
    if parser is None:
        return CrawlResult(status="error", error="Unsupported official source format")
    markdown = kind in _MARKDOWN_FORMATS
    headers = {"Accept": "text/markdown, text/plain" if markdown else "text/html"}
    if source.etag:
        headers["If-None-Match"] = source.etag
    if source.last_modified:
        headers["If-Modified-Since"] = source.last_modified
    try:
        async with build_http_client(headers) as client:
            if urlsplit(source.url).scheme != "https":
                return CrawlResult(status="error", error="Official sources require HTTPS")
            response = await safe_http_get(
                client, source.url, allow_private=False, max_redirects=0, max_retries=0,
            )
    except (httpx.HTTPError, UnsafeUrlError) as exc:
        return CrawlResult(status="error", error=f"Official source request failed ({type(exc).__name__})")
    if response.status_code == 304 and (source.etag or source.last_modified):
        return CrawlResult(
            status="not_modified",
            etag=response.headers.get("etag") or source.etag,
            last_modified=response.headers.get("last-modified") or source.last_modified,
        )
    if response.status_code != 200:
        return CrawlResult(status="error", error=f"Official source HTTP {response.status_code}")
    body = response.content.decode("utf-8-sig", errors="replace")
    if markdown and re.search(r"(?i)<(?:!doctype\s+html|html\b)", body[:1024]):
        return CrawlResult(status="error", error="Expected Markdown, received an HTML page")
    document = body if markdown else BeautifulSoup(body, "html.parser")
    url = source.url.removesuffix(".md") if markdown else source.url
    today = utc_now().date()
    valid: dict[str, CrawledEntry] = {}
    for item in parser(document, url):
        if item.title and item.published_at and item.published_at.date() <= today:
            valid.setdefault(item.url, item)
    if not valid:
        return CrawlResult(status="error", error="Official source returned no dated entries")
    entries = sorted(valid.values(), key=lambda item: item.published_at, reverse=True)
    return CrawlResult(
        status="ok",
        entries=entries[:int(config.get("max_items", 30))],
        etag=response.headers.get("etag"),
        last_modified=response.headers.get("last-modified"),
    )
