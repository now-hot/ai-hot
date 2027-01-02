from __future__ import annotations

import re

import feedparser

from app.config import settings
from app.crawler.base import CrawledEntry, CrawlResult, build_http_client, format_crawler_error, parse_datetime_utc
from app.crawler.github_deep import clean_release_notes, fetch_repo_deep_intel
from app.crawler.security import safe_http_get
from app.models import Source
from app.pipeline.extractor import clean_html_to_excerpt

_PRERELEASE_TAG_RE = re.compile(
    r"(?:^|[.\-_/ ])(?:nightly|canary|dev|snapshot|preview|alpha|beta|rc)(?:[.\-_]?\d+|\b)",
    re.I,
)
_ROLLING_BUILD_TAG_RE = re.compile(r"^b\d{4,}$", re.I)


def is_prerelease_tag(tag: str, *, is_prerelease: bool = False) -> bool:
    """Return True for nightly/canary/preview/alpha/beta/rc tags or explicit GitHub prereleases."""
    if is_prerelease:
        return True
    return bool(_PRERELEASE_TAG_RE.search((tag or "").strip()))


def is_rolling_ci_build_tag(tag: str) -> bool:
    """Return True for continuous per-commit build tags such as llama.cpp `b13895`."""
    return bool(_ROLLING_BUILD_TAG_RE.fullmatch((tag or "").strip()))


def _compose_release_excerpt(repo: str, tag: str, raw_body: str, repo_intel: dict) -> tuple[str, list[str]]:
    highlights = clean_release_notes(raw_body, max_bullets=5)
    about = (repo_intel.get("about") or repo_intel.get("readme_overview") or "").strip()
    if highlights:
        joined = "; ".join(highlights[:4])
        if about:
            excerpt = f"Key updates in {repo} {tag}: {joined}. About project: {about[:180]}"
        else:
            excerpt = f"Key updates in {repo} {tag}: {joined}."
    else:
        raw_clean = clean_html_to_excerpt(raw_body, max_chars=260)
        if raw_clean and "full changelog" not in raw_clean.lower() and len(raw_clean) >= 40:
            excerpt = f"{raw_clean} {about[:220]}".strip()
        elif about:
            excerpt = f"{repo} released version {tag}. {about[:420]}"
        else:
            excerpt = f"GitHub release {tag} published for {repo}."
    return excerpt[:560], highlights


async def _fetch_github_releases_atom(
    repo: str,
    max_items: int,
    repo_intel: dict,
    *,
    include_prereleases: bool = False,
) -> CrawlResult:
    atom_url = f"https://github.com/{repo}/releases.atom"
    try:
        async with build_http_client({"Accept": "application/atom+xml, application/xml"}) as client:
            resp = await safe_http_get(client, atom_url)
    except Exception as exc:
        return CrawlResult(status="error", error=f"GitHub Atom fallback error: {format_crawler_error(exc)}")
    if resp.status_code >= 400:
        return CrawlResult(status="error", error=f"GitHub Atom HTTP {resp.status_code}")

    parsed = feedparser.parse(resp.text)
    entries: list[CrawledEntry] = []
    seen_rolling_build = False
    scan_limit = max_items if include_prereleases else min(30, max(max_items * 3, 15))
    for raw in parsed.entries[:scan_limit]:
        rel_name = (raw.get("title") or "").strip()
        link = (raw.get("link") or "").strip()
        if not rel_name or not link:
            continue
        tag = link.rstrip("/").split("/")[-1]
        if not include_prereleases and is_prerelease_tag(tag):
            continue
        if is_rolling_ci_build_tag(tag):
            if seen_rolling_build:
                continue
            seen_rolling_build = True
        title = f"{repo} {rel_name}" if repo.lower() not in rel_name.lower() else rel_name
        raw_summary = raw.get("summary") or ""
        if not raw_summary and raw.get("content"):
            blocks = raw.get("content")
            if isinstance(blocks, list) and blocks:
                raw_summary = blocks[0].get("value", "")
        plain_body = clean_html_to_excerpt(raw_summary, max_chars=2000)
        excerpt, highlights = _compose_release_excerpt(repo, tag, plain_body, repo_intel)
        pub_raw = raw.get("updated_parsed") or raw.get("published_parsed") or raw.get("updated")
        entries.append(
            CrawledEntry(
                external_id=str(raw.get("id") or link),
                url=link,
                discussion_url=f"https://github.com/{repo}/releases/tag/{tag}" if tag else None,
                title=title[:500],
                excerpt=excerpt,
                author=(raw.get("author") or None),
                published_at=parse_datetime_utc(pub_raw),
                language="en",
                tags=[tag, "github-release"] if tag else ["github-release"],
                raw_metrics={
                    "repo": repo,
                    "tag": tag,
                    "via": "releases.atom",
                    "stars": repo_intel.get("stars", 0),
                    "forks": repo_intel.get("forks", 0),
                    "language": repo_intel.get("language", ""),
                    "release_highlights": highlights,
                    "repo_intel": repo_intel,
                },
            )
        )
        if len(entries) >= max_items:
            break
    return CrawlResult(status="ok", entries=entries)


async def fetch_github_releases(source: Source) -> CrawlResult:
    headers: dict[str, str] = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if settings.github_token:
        headers["Authorization"] = f"Bearer {settings.github_token}"
    if source.etag:
        headers["If-None-Match"] = source.etag

    cfg = source.config_json or {}
    repo = cfg.get("repo", "")
    max_items = int(cfg.get("max_items", 8))
    include_prereleases = bool(cfg.get("include_prereleases", False))
    per_page = max_items if include_prereleases else min(30, max(max_items * 3, 15))

    # Fetch cached README + repo metadata once per repo (zero GitHub REST API quota)
    repo_intel = await fetch_repo_deep_intel(repo) if repo else {}

    try:
        async with build_http_client(headers) as client:
            resp = await safe_http_get(client, source.url, params={"per_page": per_page})
    except Exception as exc:
        return CrawlResult(status="error", error=f"GitHub HTTP error: {format_crawler_error(exc)}")

    if resp.status_code == 304:
        return CrawlResult(status="not_modified", etag=resp.headers.get("etag") or source.etag)

    if resp.status_code == 403 and resp.headers.get("x-ratelimit-remaining") == "0":
        if repo:
            return await _fetch_github_releases_atom(
                repo,
                max_items,
                repo_intel,
                include_prereleases=include_prereleases,
            )
        return CrawlResult(
            status="error",
            error="GitHub API rate limit reached (configure free GITHUB_TOKEN in .env for 5000 req/hr)",
        )

    if resp.status_code >= 400:
        return CrawlResult(status="error", error=f"GitHub HTTP {resp.status_code}")

    data = resp.json()
    if not isinstance(data, list):
        return CrawlResult(status="error", error="Unexpected GitHub releases payload")

    entries: list[CrawledEntry] = []
    seen_rolling_build = False
    for rel in data[:per_page]:
        if rel.get("draft"):
            continue
        html_url = rel.get("html_url")
        tag_name = (rel.get("tag_name") or "").strip()
        rel_name = (rel.get("name") or tag_name).strip()
        if not html_url or not rel_name:
            continue
        is_pre = bool(rel.get("prerelease", False))
        if not include_prereleases and is_prerelease_tag(tag_name, is_prerelease=is_pre):
            continue
        if is_rolling_ci_build_tag(tag_name):
            if seen_rolling_build:
                continue
            seen_rolling_build = True

        prefix = repo or source.name.replace("GitHub · ", "")
        title = f"{prefix} {rel_name}"
        if tag_name and tag_name not in title:
            title = f"{prefix} {tag_name} — {rel_name}"

        body = rel.get("body") or ""
        excerpt, highlights = _compose_release_excerpt(prefix, tag_name, body, repo_intel)
        pub_at = parse_datetime_utc(rel.get("published_at") or rel.get("created_at"))
        author_obj = rel.get("author") or {}

        entries.append(
            CrawledEntry(
                external_id=str(rel.get("id") or html_url),
                url=html_url,
                discussion_url=html_url,
                title=title[:500],
                excerpt=excerpt,
                author=author_obj.get("login"),
                published_at=pub_at,
                language="en",
                tags=[tag_name, "github-release"] if tag_name else ["github-release"],
                raw_metrics={
                    "repo": repo,
                    "tag": tag_name,
                    "prerelease": is_pre,
                    "stars": repo_intel.get("stars", 0),
                    "forks": repo_intel.get("forks", 0),
                    "language": repo_intel.get("language", ""),
                    "release_highlights": highlights,
                    "repo_intel": repo_intel,
                },
            )
        )
        if len(entries) >= max_items:
            break

    return CrawlResult(
        status="ok",
        entries=entries,
        etag=resp.headers.get("etag"),
    )
