from __future__ import annotations

import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from app.crawler.base import build_http_client
from app.crawler.security import safe_http_get

_NOISE_PARA_RE = re.compile(
    r"(subscribe\s+to|sign\s+up\s+for|newsletter|cookie|privacy\s+policy|terms\s+of\s+service|"
    r"all\s+rights\s+reserved|follow\s+us\s+on|share\s+this\s+article|advertisement|"
    r"related\s+articles|recommended\s+stories|enable\s+javascript|log\s+in\s+to|点击关注|扫码关注|版权所有|免责声明)",
    re.I,
)

# Concrete hard signals: prices, percentages, params, context windows, benchmarks, funding
_HARD_SIGNAL_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("价格/融资", re.compile(r"(?:\$|€|¥)\s?\d+(?:\.\d+)?\s?(?:[BMK]|billion|million|thousand|/M|/1M|/hr|/hour|美元|亿美元|万元|元)?", re.I)),
    ("量化指标", re.compile(r"(?<![a-zA-Z0-9])\d+(?:\.\d+)?\s?(?:%|x\s+faster|倍|ms|tok/s|tokens?/s|tps)(?![a-zA-Z0-9])", re.I)),
    ("规模/上下文", re.compile(r"(?<![a-zA-Z0-9])\d+(?:\.\d+)?\s?(?:[BMK]\s*(?:params?|parameters?|context|tokens?)|[0-9]+[BM])(?![a-zA-Z0-9])", re.I)),
    ("评测基准", re.compile(r"\b(?:SWE-?bench|GPQA|AIME|MMLU|HumanEval|LiveCodeBench|MMMU|Arena|LMSYS|Artificial\s+Analysis)\b[^.,;\n]{0,36}", re.I)),
]

_SKIP_ARTICLE_HOSTS = {
    "news.ycombinator.com",
    "github.com",
    "x.com",
    "xbangdan.com",
    "twitter.com",
    "reddit.com",
    "www.reddit.com",
    "v2ex.com",
    "www.v2ex.com",
    "arxiv.org",
}


def extract_hard_signals(text: str, limit: int = 6) -> list[str]:
    """Extract concrete numbers, prices, benchmarks, and scale figures from text."""
    if not text:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for _label, pat in _HARD_SIGNAL_PATTERNS:
        for m in pat.finditer(text):
            val = re.sub(r"\s+", " ", m.group(0)).strip(" .,;:()[]{}")
            if len(val) < 2 or val.lower() in seen:
                continue
            # Avoid bare single-digit numbers or plain years like 2026
            if re.fullmatch(r"\d{1,4}", val):
                continue
            seen.add(val.lower())
            found.append(val)
            if len(found) >= limit:
                return found
    return found


def extract_paragraphs_from_html(html: str, max_paragraphs: int = 5, max_total_chars: int = 1900) -> list[str]:
    """Extract clean, high-signal main-body paragraphs from an article HTML page."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "iframe", "nav", "header", "footer", "aside", "form", "button"]):
        tag.decompose()

    # Prefer semantic article/main container if it has substantial text
    container = soup.find("article") or soup.find("main") or soup.body or soup
    raw_paras = [re.sub(r"\s+", " ", p.get_text(" ", strip=True)).strip() for p in container.find_all(["p", "li"])]

    clean_paras: list[str] = []
    total_chars = 0
    seen: set[str] = set()
    for p in raw_paras:
        if len(p) < 42 or len(p) > 650:
            continue
        if _NOISE_PARA_RE.search(p):
            continue
        key = p[:60].lower()
        if key in seen:
            continue
        seen.add(key)
        clean_paras.append(p)
        total_chars += len(p)
        if len(clean_paras) >= max_paragraphs or total_chars >= max_total_chars:
            break

    # Fallback to meta description if page is JS-rendered / paywalled
    if not clean_paras:
        for sel in (
            ("meta", {"property": "og:description"}),
            ("meta", {"name": "description"}),
        ):
            tag = soup.find(*sel)
            if tag and tag.get("content"):
                desc = re.sub(r"\s+", " ", str(tag["content"])).strip()
                if len(desc) >= 40:
                    clean_paras.append(desc)
                    break

    return clean_paras


async def fetch_full_article_paragraphs(url: str, *, max_paragraphs: int = 5) -> dict:
    """SSRF-safe on-demand / batch article reader returning multi-paragraph facts + hard signals."""
    if not url:
        return {"ok": False, "paragraphs": [], "hard_signals": []}
    host = urlsplit(url).netloc.lower()
    if host in _SKIP_ARTICLE_HOSTS or url.lower().endswith(".pdf"):
        return {"ok": False, "paragraphs": [], "hard_signals": []}

    try:
        async with build_http_client({"Accept": "text/html,application/xhtml+xml"}, timeout_seconds=7.0) as client:
            resp = await safe_http_get(client, url, max_bytes=1_500_000)
            if resp.status_code >= 400:
                return {"ok": False, "paragraphs": [], "hard_signals": []}
            ct = (resp.headers.get("content-type") or "").lower()
            if "html" not in ct and "xml" not in ct:
                return {"ok": False, "paragraphs": [], "hard_signals": []}
            paras = extract_paragraphs_from_html(resp.text, max_paragraphs=max_paragraphs)
            signals = extract_hard_signals(" ".join(paras))
            return {"ok": bool(paras), "paragraphs": paras, "hard_signals": signals}
    except Exception:
        return {"ok": False, "paragraphs": [], "hard_signals": []}
