from __future__ import annotations

import asyncio
from datetime import timedelta
import re

from bs4 import BeautifulSoup

from app.crawler.base import CrawledEntry, CrawlResult, build_http_client, format_crawler_error
from app.crawler.github_deep import fetch_repo_deep_intel
from app.crawler.security import safe_http_get
from app.database import utc_now
from app.models import Source
from app.pipeline.classifier import is_ai_relevant

_STARS_TODAY_RE = re.compile(r"([\d,]+)\s+stars?\s+today", re.I)


def _parse_int_text(raw: str) -> int:
    s = (raw or "").strip().replace(",", "")
    try:
        return int(s)
    except ValueError:
        return 0


async def fetch_github_trending_ai(source: Source) -> CrawlResult:
    """Fetch daily trending AI open-source repositories from github.com/trending with deep README intel."""
    cfg = source.config_json or {}
    max_items = int(cfg.get("max_items", 10))
    enrich_readme = bool(cfg.get("enrich_readme", True))

    try:
        async with build_http_client({"Accept": "text/html,application/xhtml+xml"}) as client:
            resp = await safe_http_get(client, source.url)
    except Exception as exc:
        return CrawlResult(status="error", error=f"GitHub Trending HTTP error: {format_crawler_error(exc)}")

    if resp.status_code >= 400:
        return CrawlResult(status="error", error=f"GitHub Trending HTTP {resp.status_code}")

    soup = BeautifulSoup(resp.text, "html.parser")
    rows = soup.select("article.Box-row")
    parsed_repos: list[dict] = []

    for row in rows:
        link_el = row.select_one("h2 a[href]")
        if not link_el:
            continue
        href = str(link_el.get("href") or "").strip().strip("/")
        parts = [p for p in href.split("/") if p]
        if len(parts) < 2:
            continue
        full_name = f"{parts[0]}/{parts[1]}"

        desc_el = row.select_one("p")
        desc = " ".join(desc_el.get_text(" ", strip=True).split()) if desc_el else ""
        if not is_ai_relevant(full_name, desc):
            continue

        lang_el = row.select_one("span[itemprop='programmingLanguage']")
        lang = lang_el.get_text(strip=True) if lang_el else ""

        # Parse total stars and forks from stargazers / forks links inside the row
        total_stars = 0
        forks = 0
        for a in row.select("a[href]"):
            a_href = str(a.get("href") or "")
            if a_href.endswith("/stargazers"):
                total_stars = _parse_int_text(a.get_text(" ", strip=True))
            elif a_href.endswith("/forks"):
                forks = _parse_int_text(a.get_text(" ", strip=True))

        row_text = row.get_text(" ", strip=True)
        m_today = _STARS_TODAY_RE.search(row_text)
        stars_today = _parse_int_text(m_today.group(1)) if m_today else 0

        parsed_repos.append(
            {
                "owner": parts[0],
                "full_name": full_name,
                "desc": desc,
                "lang": lang,
                "total_stars": total_stars,
                "forks": forks,
                "stars_today": stars_today,
            }
        )
        if len(parsed_repos) >= max_items:
            break

    # Concurrently enrich top AI repos with README overview, feature bullets & quickstart
    repo_intels: dict[str, dict] = {}
    if enrich_readme and parsed_repos:
        sem = asyncio.Semaphore(4)

        async def _enrich(r: dict) -> tuple[str, dict]:
            async with sem:
                info = await fetch_repo_deep_intel(
                    r["full_name"],
                    stars_today=r["stars_today"],
                    known_stars=r["total_stars"],
                    known_forks=r["forks"],
                    known_language=r["lang"],
                    known_desc=r["desc"],
                )
                return r["full_name"], info

        pairs = await asyncio.gather(*[_enrich(r) for r in parsed_repos])
        repo_intels = dict(pairs)

    entries: list[CrawledEntry] = []
    now = utc_now()
    # Daily trending is a 24h rolling board, not a breaking launch published at `now`.
    # Anchor to the midpoint of the 24h window so it never gets a fake "0s ago" freshness spike.
    board_published_at = now - timedelta(hours=12)
    for r in parsed_repos:
        full_name = r["full_name"]
        url = f"https://github.com/{full_name}"
        intel = repo_intels.get(full_name) or {
            "repo": full_name,
            "repo_url": url,
            "stars": r["total_stars"],
            "forks": r["forks"],
            "stars_today": r["stars_today"],
            "language": r["lang"],
            "about": r["desc"],
            "topics": [],
            "readme_overview": "",
            "feature_highlights": [],
            "install_hint": "",
        }

        stars_badge = f" (+{r['stars_today']} stars/day)" if r["stars_today"] else ""
        title = f"GitHub Trending: {full_name}{stars_badge}"

        # Build rich multi-sentence English excerpt combining description + README overview
        desc_parts = [p for p in [r["desc"], intel.get("readme_overview") or ""] if p]
        combined_desc = " ".join(desc_parts)
        meta_bits = [b for b in [r["lang"], f"{r['total_stars']:,} stars" if r["total_stars"] else "", f"+{r['stars_today']} today" if r["stars_today"] else ""] if b]
        excerpt = (f"{combined_desc[:460]} ({' · '.join(meta_bits)})" if meta_bits else combined_desc[:540]).strip()

        tags = ["github-trending"]
        if r["lang"]:
            tags.append(r["lang"].lower())
        for tp in (intel.get("topics") or [])[:4]:
            if tp.lower() not in tags:
                tags.append(tp.lower())

        entries.append(
            CrawledEntry(
                external_id=f"gh-trending:{full_name}:{now.strftime('%Y-%m-%d')}",
                url=url,
                discussion_url=f"{url}/issues",
                title=title[:500],
                excerpt=excerpt[:560],
                author=r["owner"],
                published_at=board_published_at,
                language="en",
                tags=tags[:8],
                raw_metrics={
                    "repo": full_name,
                    "stars": intel.get("stars") or r["total_stars"],
                    "forks": intel.get("forks") or r["forks"],
                    "stars_today": r["stars_today"],
                    "language": intel.get("language") or r["lang"],
                    "platform": "GitHub Trending",
                    "published_precision": "daily_board",
                    "repo_intel": intel,
                },
            )
        )

    return CrawlResult(status="ok", entries=entries)
