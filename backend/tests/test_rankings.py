from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.config import settings
from app.models import Event, SystemSetting
from app.routers import rankings

NOW = datetime(2026, 12, 16, tzinfo=timezone.utc)


def _enable(monkeypatch, plan="free"):
    monkeypatch.setattr(settings, "aa_public_rankings", plan)
    monkeypatch.setattr(settings, "aa_api_key", type(settings.aa_api_key)("fixture-only"))
    monkeypatch.setattr(settings, "aihot_public_mode", True)


def _page(number, pages=2):
    return {
        "tier": "pro", "intelligence_index_version": 5,
        "pagination": {"page": number, "page_size": 1, "total_pages": pages, "has_more": number < pages},
        "data": [{
            "id": str(number), "name": "Test (Max)" if number == 1 else "Test (Low)",
            "model_creator": {"name": "Lab", "private": "ignored-field"},
            "evaluations": {
                "artificial_analysis_intelligence_index": 44.85 if number == 1 else 0,
                "artificial_analysis_coding_index": 99, "frontiercode_v2_0": 0.484 if number == 1 else None,
            },
            "performance_v3": {"mean_output_tokens_per_second": 82.16 if number == 1 else None},
            "performance": {"median_output_tokens_per_second": 999},
            "artificial_analysis_intelligence_index_cost": {"total_cost": 820, "cost_per_task": {"total_cost": 0.0159}},
        }],
    }


def test_external_links_only_without_permission_or_key(client, db_session, monkeypatch):
    _enable(monkeypatch, "off")
    db_session.add(SystemSetting(key="public_model_rankings_v1", value_json={"items": ["mixed-source"]}))
    db_session.add(SystemSetting(key="public_rankings_aa_v2_free", value_json={"models": ["past"], "next_check": 9999999999}))
    db_session.commit()
    assert client.get("/api/rankings").json() == {"state": "external"}
    monkeypatch.setattr(settings, "aa_public_rankings", "free")
    monkeypatch.setattr(settings, "aa_api_key", type(settings.aa_api_key)(""))
    assert client.get("/api/rankings").json() == {"state": "external"}


@pytest.mark.parametrize("plan", ["free", "pro"])
def test_aa_only_publishes_complete_official_variants(client, monkeypatch, plan):
    _enable(monkeypatch, plan)
    calls = []

    async def fetch(http, url, **kwargs):
        calls.append((url, kwargs, http.headers.get("x-api-key")))
        return httpx.Response(200, request=httpx.Request("GET", url), json=_page(kwargs["params"]["page"]))

    monkeypatch.setattr(rankings, "safe_http_get", fetch)
    assert client.get("/api/rankings").json() == {"state": "syncing"}
    response = client.get("/api/rankings")
    result = response.json()
    assert result["state"] == "ready" and result["version"] == 5
    assert "fixture-only" not in response.text and "ignored-field" not in response.text
    assert result["models"][0] == {
        "id": "1", "name": "Test (Max)", "organization": "Lab", "intelligence": 44.85,
        "speed": 82.16, "coding": 0.484 if plan == "pro" else None, "cost": 0.0159,
    }
    second = result["models"][1]
    assert second["name"] == "Test (Low)" and second["intelligence"] == 0
    assert second["speed"] is None and second["coding"] is None
    assert client.get("/api/rankings").json() == result
    assert [kwargs["params"]["page"] for _, kwargs, _ in calls] == [1, 2]
    for url, kwargs, key in calls:
        assert url == "https://artificialanalysis.ai/api/v2/language/models" + ("/free" if plan == "free" else "")
        assert key == "fixture-only" and kwargs["max_redirects"] == 0 and kwargs["allow_private"] is False


@pytest.mark.parametrize("problem", ["duplicate", "version", "empty", "unexpected_units", "wrong_page", "missing"])
def test_aa_rejects_partial_or_incompatible_snapshots(client, monkeypatch, problem):
    _enable(monkeypatch, "pro")

    async def fetch(http, url, **kwargs):
        item = _page(kwargs["params"]["page"])
        if kwargs["params"]["page"] == 2:
            if problem == "duplicate":
                item["data"][0]["id"] = "1"
            elif problem == "version":
                item["intelligence_index_version"] = 6
            elif problem == "empty":
                item["data"] = []
            elif problem == "unexpected_units":
                item["data"][0]["evaluations"]["frontiercode_v2_0"] = 48.4
            elif problem == "wrong_page":
                item["pagination"]["page"] = 1
            else:
                raise TimeoutError()
        return httpx.Response(200, request=httpx.Request("GET", url), json=item)

    monkeypatch.setattr(rankings, "safe_http_get", fetch)
    assert client.get("/api/rankings").json() == {"state": "syncing"}
    assert client.get("/api/rankings").json() == {"state": "unavailable"}


def test_failed_refresh_hides_expired_scores_and_honors_retry_after(client, monkeypatch):
    _enable(monkeypatch)
    calls = []
    clock = [NOW]
    monkeypatch.setattr(rankings, "utc_now", lambda: clock[0])

    async def fetch(http, url, **kwargs):
        calls.append(1)
        if len(calls) > 1:
            return httpx.Response(429, request=httpx.Request("GET", url), headers={"Retry-After": "7200"})
        return httpx.Response(200, request=httpx.Request("GET", url), json=_page(1, 1))

    monkeypatch.setattr(rankings, "safe_http_get", fetch)
    client.get("/api/rankings")
    assert client.get("/api/rankings").json()["state"] == "ready"
    clock[0] += timedelta(hours=3)
    assert client.get("/api/rankings").json() == {"state": "syncing"}
    clock[0] += timedelta(minutes=70)
    assert client.get("/api/rankings").json() == {"state": "unavailable"}
    assert len(calls) == 2


def test_heat_counts_unique_events_over_full_windows(db_session):
    db = db_session
    db.add_all(
        Event(slug="bulk-" + str(i), title="Gemini 4", last_activity_at=NOW - timedelta(hours=1))
        for i in range(1005)
    )
    db.add_all([
        Event(slug="old", title="Claude", last_activity_at=NOW - timedelta(days=60)),
        Event(slug="prior", title="Claude", last_activity_at=NOW - timedelta(days=7)),
        Event(slug="official", title="Claude and ChatGPT", title_zh="Claude 与 GPT", entities_json=["Claude", "GPT", "Gemini"],
              last_activity_at=NOW - timedelta(days=4)),
        Event(slug="debate", title="Claude 跟 Qwen3 怎么选", content_kind="discourse", entities_json=["千问"],
              last_activity_at=NOW - timedelta(hours=3)),
        Event(slug="future", title="GPT", last_activity_at=NOW + timedelta(minutes=1)),
        Event(slug="unrelated", title="an autograph and Philadelphia", last_activity_at=NOW),
    ])
    db.commit()
    week = rankings._heat(db, 7, NOW)
    assert week["comparable"] and week["scanned"] == 1008
    items = {item["name"]: item for item in week["items"]}
    assert list(items) == ["Gemini", "Claude", "GPT", "Qwen"]
    assert items["Gemini"]["score"] == 1006 and len(items["Gemini"]["events"]) == 5
    assert items["Claude"]["previous"] == 1 and items["Claude"]["community"] == 1
    assert items["GPT"]["news"] == 1 and items["Qwen"]["score"] == 1
    assert rankings._heat(db, 1, NOW)["items"][0]["score"] == 1005


def test_public_heat_excludes_private_state_and_incomplete_trends(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "aihot_public_mode", True)
    monkeypatch.setattr(rankings, "utc_now", lambda: NOW)
    db_session.add(Event(slug="a", title="DeepSeek V4", bookmarked=True, last_activity_at=NOW))
    db_session.commit()
    response = client.get("/api/rankings/heat?days=30")
    assert response.status_code == 200 and "bookmarked" not in response.text
    assert not response.json()["comparable"] and response.json()["items"][0]["previous"] is None
    assert client.get("/api/rankings/heat?days=90").status_code == 422
