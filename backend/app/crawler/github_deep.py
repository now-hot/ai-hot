from __future__ import annotations

import re
from typing import Any

from bs4 import BeautifulSoup

from app.crawler.base import build_http_client
from app.crawler.security import safe_http_get

_BADGE_LINE_RE = re.compile(
    r"^\s*(?:!\[[^\]]*\]\([^)]*\)|\[!\[[^\]]*\]\([^)]*\)\]\([^)]*\)|"
    r"\[[^\]]+\]:\s*https?://|"
    r"<img\b|<a\b[^>]*>\s*<img\b|<p\s+align=|<div\s+align=|</?(?:p|div|center|picture|source|br|hr)\b).*$",
    re.I,
)
_JUNK_OVERVIEW_RE = re.compile(
    r"(img\.shields\.io|PRs%20sort%3A|\[[^\]]+\]:\s*https?://|^v\d+\.\d+(?:\.\d+)?\s*/\s*\w+\s*/)",
    re.I,
)
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
_MD_IMG_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_INSTALL_CMD_RE = re.compile(
    r"((?:pip|pip3|uv\s+pip|uv\s+tool|npm|pnpm|npx|yarn|bun|brew|cargo|go|docker|git\s+clone|curl)\s+[^\n`]{6,110})",
    re.I,
)
_FEATURE_HEADING_RE = re.compile(
    r"^#{1,3}\s+.*(feature|highlight|capability|capabilities|why\s+|what\s+is|key\s+|core\s+|overview|about|功能|特性|亮点|简介)",
    re.I,
)
_BOILERPLATE_RELEASE_RE = re.compile(
    r"(full\s+changelog|what'?s\s+changed|new\s+contributors|made\s+their\s+first\s+contribution|"
    r"bump\s+[\w\-/]+\s+from\s+|dependabot|github\.com/[^/\s]+/[^/\s]+/compare/)",
    re.I,
)
_PR_REF_RE = re.compile(r"\s+by\s+@[\w\-]+\s+in\s+https?://\S+", re.I)

# Simple in-process cache so repeated releases from the same repo do not re-fetch README
_REPO_INTEL_CACHE: dict[str, dict[str, Any]] = {}


def _strip_markdown(text: str) -> str:
    s = _MD_IMG_RE.sub("", text)
    s = _MD_LINK_RE.sub(r"\1", s)
    s = _HTML_TAG_RE.sub(" ", s)
    s = re.sub(r"[`*_~]+", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def parse_readme_markdown(md_text: str) -> dict[str, Any]:
    """Extract clean overview paragraphs, feature bullets, and quickstart install command from README.md."""
    if not md_text:
        return {"readme_overview": "", "feature_highlights": [], "install_hint": ""}

    # Find quickstart / install command inside code blocks first
    install_hint = ""
    code_blocks = re.findall(r"```(?:bash|sh|shell|zsh|console|text|)?\n(.*?)```", md_text, flags=re.S | re.I)
    for block in code_blocks[:8]:
        m = _INSTALL_CMD_RE.search(block)
        if m:
            install_hint = m.group(1).strip()
            break

    # Remove fenced code blocks for prose parsing
    no_code = re.sub(r"```.*?```", "\n", md_text, flags=re.S)
    lines = no_code.splitlines()

    overview_paras: list[str] = []
    feature_bullets: list[str] = []
    in_feature_section = False
    para_buf: list[str] = []

    def _flush_para():
        if not para_buf:
            return
        cleaned = _strip_markdown(" ".join(para_buf))
        para_buf.clear()
        if (
            len(cleaned) >= 45
            and not _JUNK_OVERVIEW_RE.search(cleaned)
            and cleaned.count(" / ") < 4
            and not cleaned.lower().startswith(("license", "copyright", "table of contents", "english |"))
        ):
            overview_paras.append(cleaned)

    for raw_line in lines[:240]:
        line = raw_line.strip()
        if not line:
            _flush_para()
            continue
        if _BADGE_LINE_RE.match(line):
            continue
        if line.startswith("#"):
            _flush_para()
            in_feature_section = bool(_FEATURE_HEADING_RE.match(line))
            continue
        if line.startswith(("|", "---", "===", ">")):
            if line.startswith(">"):
                qtxt = _strip_markdown(line.lstrip("> "))
                if len(qtxt) >= 45 and len(overview_paras) < 2:
                    overview_paras.append(qtxt)
            continue

        bullet_m = re.match(r"^(?:[-*+•]|\d+\.)\s+(.*)$", line)
        if bullet_m:
            _flush_para()
            btxt = _strip_markdown(bullet_m.group(1))
            if len(btxt) >= 20 and len(btxt) <= 220:
                if in_feature_section or len(feature_bullets) < 5:
                    if btxt not in feature_bullets:
                        feature_bullets.append(btxt)
            continue

        if len(overview_paras) < 3:
            para_buf.append(line)

    _flush_para()

    overview = " ".join(overview_paras[:3])[:950]
    return {
        "readme_overview": overview,
        "feature_highlights": feature_bullets[:5],
        "install_hint": install_hint[:140],
    }


def clean_release_notes(body: str, max_bullets: int = 5) -> list[str]:
    """Extract substantive feature/fix highlights from GitHub release Markdown, dropping compare-link boilerplate."""
    if not body:
        return []
    highlights: list[str] = []
    for raw_line in body.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if _BOILERPLATE_RELEASE_RE.search(line):
            continue
        line = re.sub(r"^(?:[-*+•]|\d+\.)\s+", "", line)
        line = _PR_REF_RE.sub("", line)
        cleaned = _strip_markdown(line)
        if len(cleaned) < 18 or cleaned.lower().startswith("http"):
            continue
        if cleaned not in highlights:
            highlights.append(cleaned[:220])
        if len(highlights) >= max_bullets:
            break
    return highlights


def _parse_compact_count(raw: str) -> int:
    s = (raw or "").strip().lower().replace(",", "")
    if not s:
        return 0
    try:
        if s.endswith("k"):
            return int(float(s[:-1]) * 1000)
        if s.endswith("m"):
            return int(float(s[:-1]) * 1_000_000)
        return int(float(s))
    except ValueError:
        return 0


async def fetch_repo_deep_intel(
    repo: str,
    *,
    stars_today: int = 0,
    known_stars: int = 0,
    known_forks: int = 0,
    known_language: str = "",
    known_desc: str = "",
) -> dict[str, Any]:
    """Fetch zero-rate-limit README overview, feature bullets, topics & stars for a GitHub repository."""
    repo_clean = (repo or "").strip().strip("/")
    if "/" not in repo_clean:
        return {}

    cached = _REPO_INTEL_CACHE.get(repo_clean)
    if cached:
        merged = dict(cached)
        if stars_today:
            merged["stars_today"] = stars_today
        if known_stars and not merged.get("stars"):
            merged["stars"] = known_stars
        if known_forks and not merged.get("forks"):
            merged["forks"] = known_forks
        return merged

    intel: dict[str, Any] = {
        "repo": repo_clean,
        "repo_url": f"https://github.com/{repo_clean}",
        "stars": known_stars,
        "forks": known_forks,
        "stars_today": stars_today,
        "language": known_language,
        "about": known_desc,
        "topics": [],
        "readme_overview": "",
        "feature_highlights": [],
        "install_hint": "",
    }

    try:
        async with build_http_client({"Accept": "text/plain, text/html, */*"}, timeout_seconds=7.0) as client:
            # 1. Fetch README.md via raw.githubusercontent.com HEAD alias (single fast call, zero API quota!)
            readme_text = ""
            try:
                r = await safe_http_get(
                    client,
                    f"https://raw.githubusercontent.com/{repo_clean}/HEAD/README.md",
                    max_bytes=220_000,
                )
                if r.status_code == 200 and len(r.text) > 80:
                    readme_text = r.text
            except Exception:
                pass

            if readme_text:
                parsed = parse_readme_markdown(readme_text)
                intel["readme_overview"] = parsed["readme_overview"]
                intel["feature_highlights"] = parsed["feature_highlights"]
                intel["install_hint"] = parsed["install_hint"]

            # 2. Lightweight repo page meta scrape only if stars are missing
            if not intel["stars"]:
                try:
                    page = await safe_http_get(client, f"https://github.com/{repo_clean}", max_bytes=400_000)
                    if page.status_code == 200:
                        soup = BeautifulSoup(page.text, "html.parser")
                        if not intel["about"]:
                            about_el = soup.select_one("p.f4.my-3")
                            if about_el:
                                intel["about"] = about_el.get_text(" ", strip=True)[:320]
                        star_el = soup.select_one("#repo-stars-counter-star")
                        if star_el:
                            raw_s = star_el.get("title") or star_el.get_text(strip=True)
                            intel["stars"] = _parse_compact_count(str(raw_s))
                        if not intel["forks"]:
                            fork_el = soup.select_one("#repo-network-counter")
                            if fork_el:
                                raw_f = fork_el.get("title") or fork_el.get_text(strip=True)
                                intel["forks"] = _parse_compact_count(str(raw_f))
                        topics = [
                            a.get_text(strip=True)
                            for a in soup.select("a.topic-tag")
                            if a.get_text(strip=True)
                        ]
                        if topics:
                            intel["topics"] = topics[:8]
                        if not intel["language"]:
                            lang_el = soup.select_one("span.color-fg-default.text-bold.mr-1")
                            if lang_el:
                                intel["language"] = lang_el.get_text(strip=True)
                except Exception:
                    pass
    except Exception:
        pass

    _REPO_INTEL_CACHE[repo_clean] = dict(intel)
    return intel
