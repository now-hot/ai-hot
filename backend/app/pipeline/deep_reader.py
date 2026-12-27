from __future__ import annotations

import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from app.crawler.base import build_http_client
from app.crawler.security import safe_http_get

_NOISE_PARA_RE = re.compile(
    r"(subscribe\s+to|sign\s+up\s+for|newsletter|cookie|privacy\s+policy|terms\s+of\s+service|"
    r"all\s+rights\s+reserved|follow\s+us\s+on|share\s+this\s+article|advertisement|"
    r"related\s+articles|recommended\s+stories|enable\s+javascript|log\s+in\s+to|"
    r"点击关注|扫码关注|版权所有|免责声明|img\.shields\.io|PRs%20sort%3A)",
    re.I,
)

# Junk summaries that must never be displayed as article summaries or headlines
_JUNK_SUMMARY_RE = re.compile(
    r"(^\[[^\]]+\]\s*[:：]\s*https?://|img\.shields\.io|PRs%20sort%3A|"
    r"^v\d+\.\d+(?:\.\d+)?\s*/\s*\w+\s*/|"
    r"^Hacker\s+News\s+AI\s+(?:community\s+thread\s+with|社区(?:帖子|主题))|"
    r"^GitHub\s+release\s+\S+\s+published\s+for\s+|"
    r"^(?:Full\s+Changelog|See\s+full\s+changelog|完整变更日志)\s*[:：]?)",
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

_NON_ZH_EN_SCRIPT_RE = re.compile(
    r"[\u3040-\u30ff\uac00-\ud7af\u0400-\u04ff\u0600-\u06ff\u0e00-\u0e7f]"
)


def is_foreign_non_zh_en(text: str) -> bool:
    """Detect Japanese Kana, Korean Hangul, Cyrillic, Arabic, or Thai scripts that should not pollute ZH/EN feeds."""
    if not text:
        return False
    hits = len(_NON_ZH_EN_SCRIPT_RE.findall(text))
    return hits >= 4 and hits / max(1, len(text)) >= 0.08


def _norm_comparable(text: str) -> str:
    return re.sub(r"[\s。\.!！?？:：;；—–\-_\"'“”‘’]+", "", (text or "").lower())


def is_low_quality_summary(title: str, summary: str) -> bool:
    """Return True when a summary is empty, repeats the title, or contains machine/badge/HN boilerplate."""
    clean = re.sub(r"\s+", " ", (summary or "").strip())
    if not clean or len(clean) < 28:
        return True
    if _JUNK_SUMMARY_RE.search(clean):
        return True
    if clean.count(" / ") >= 4 and len(clean) < 160:
        return True
    t_norm = _norm_comparable(title)
    s_norm = _norm_comparable(clean)
    if not s_norm:
        return True
    if t_norm and (s_norm == t_norm or (len(s_norm) <= len(t_norm) + 12 and t_norm in s_norm)):
        return True
    return False


def clean_summary_text(title: str, summary: str) -> str:
    """Return a clean summary string, or '' when the summary is junk or just repeats the title."""
    clean = re.sub(r"\s+", " ", (summary or "").strip())
    if is_low_quality_summary(title, clean):
        return ""
    return clean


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
            if re.fullmatch(r"\d{1,4}", val):
                continue
            seen.add(val.lower())
            found.append(val)
            if len(found) >= limit:
                return found
    return found


def _filter_clean_paragraphs(raw_paras: list[str], *, max_paragraphs: int, max_total_chars: int) -> list[str]:
    clean_paras: list[str] = []
    total_chars = 0
    seen: set[str] = set()
    for raw in raw_paras:
        p = re.sub(r"\s+", " ", (raw or "").strip())
        if len(p) < 42 or len(p) > 680:
            continue
        if _NOISE_PARA_RE.search(p) or _JUNK_SUMMARY_RE.search(p):
            continue
        if p.count(" / ") >= 4 and len(p) < 160:
            continue
        key = p[:60].lower()
        if key in seen:
            continue
        seen.add(key)
        clean_paras.append(p)
        total_chars += len(p)
        if len(clean_paras) >= max_paragraphs or total_chars >= max_total_chars:
            break
    return clean_paras


def extract_paragraphs_from_html(html: str, max_paragraphs: int = 5, max_total_chars: int = 1900) -> list[str]:
    """Extract clean, high-signal main-body paragraphs using trafilatura first, falling back to semantic HTML."""
    # Strategy 1: trafilatura (high precision main-article extraction when installed)
    try:
        import trafilatura

        extracted = trafilatura.extract(
            html,
            include_comments=False,
            include_tables=False,
            include_links=False,
            no_fallback=False,
        )
        if extracted:
            raw_chunks = [ln.strip() for ln in extracted.splitlines() if ln.strip()]
            traf_paras = _filter_clean_paragraphs(
                raw_chunks,
                max_paragraphs=max_paragraphs,
                max_total_chars=max_total_chars,
            )
            if traf_paras:
                return traf_paras
    except Exception:
        pass

    # Strategy 2: BeautifulSoup semantic article/main extraction
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "iframe", "nav", "header", "footer", "aside", "form", "button"]):
        tag.decompose()

    container = soup.find("article") or soup.find("main") or soup.body or soup
    raw_paras = [p.get_text(" ", strip=True) for p in container.find_all(["p", "li"])]
    clean_paras = _filter_clean_paragraphs(
        raw_paras,
        max_paragraphs=max_paragraphs,
        max_total_chars=max_total_chars,
    )

    # Strategy 3: fallback to meta description if page is JS-rendered / paywalled
    if not clean_paras:
        for sel in (
            ("meta", {"property": "og:description"}),
            ("meta", {"name": "description"}),
        ):
            tag = soup.find(*sel)
            if tag and tag.get("content"):
                desc = re.sub(r"\s+", " ", str(tag["content"])).strip()
                if len(desc) >= 40 and not _NOISE_PARA_RE.search(desc):
                    clean_paras.append(desc)
                    break

    return clean_paras


async def fetch_full_article_paragraphs(url: str, *, max_paragraphs: int = 5) -> dict:
    """SSRF-safe on-demand / batch article reader returning multi-paragraph facts + hard signals."""
    if not url:
        return {"ok": False, "paragraphs": [], "hard_signals": []}
    host = urlsplit(url).netloc.lower()
    if host in {"x.com", "www.x.com", "twitter.com", "www.twitter.com", "fxtwitter.com", "vxtwitter.com"}:
        from app.config import settings
        from app.crawler.express_collector import extract_x_status_id, fetch_x_fxtwitter_thread

        if settings.x_fxtwitter_enabled and extract_x_status_id(url):
            try:
                thread = await fetch_x_fxtwitter_thread(url, max_segments=max(1, max_paragraphs))
                if thread and thread.get("paragraphs"):
                    paras = [
                        re.sub(r"\s+", " ", p).strip()[:680]
                        for p in thread["paragraphs"]
                        if (p or "").strip()
                    ][:max_paragraphs]
                    signals = extract_hard_signals(" ".join(paras))
                    return {"ok": bool(paras), "paragraphs": paras, "hard_signals": signals}
            except Exception:
                return {"ok": False, "paragraphs": [], "hard_signals": []}
        return {"ok": False, "paragraphs": [], "hard_signals": []}

    if host in _SKIP_ARTICLE_HOSTS or url.lower().endswith(".pdf"):
        return {"ok": False, "paragraphs": [], "hard_signals": []}

    try:
        async with build_http_client({"Accept": "text/html,application/xhtml+xml"}, timeout_seconds=9.0) as client:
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
