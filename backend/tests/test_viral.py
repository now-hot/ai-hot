from datetime import timedelta

from app.database import utc_now
from app.pipeline.express_classifier import viral_verdict


def _v(likes=0, views=0, hours=30, role="blogger", official=False, cat="opinion", platform="x", reposts=0):
    now = utc_now()
    return viral_verdict(
        platform=platform, author_role=role, is_official=official, express_category=cat,
        metrics={"likes": likes, "views": views}, repost_accounts_count=reposts,
        published_at=now - timedelta(hours=hours), now=now,
    )[0]


def test_english_account_needs_500_likes_after_a_day():
    assert _v(likes=500)
    assert not _v(likes=499)
    assert _v(views=50000)


def test_fresh_posts_get_a_lower_bar():
    assert _v(likes=100, hours=0.5)
    assert not _v(likes=100, hours=30)


def test_chinese_creators_and_official_launches_use_their_own_bar():
    assert _v(likes=100, role="cn_creator")
    assert _v(likes=200, role="company", official=True, cat="new_model")
    assert not _v(likes=200, role="company", official=True, cat="opinion")


def test_multi_account_repost_counts_and_non_social_official_items_pass():
    assert _v(likes=0, reposts=2)
    assert _v(platform="github", official=True)
    assert not _v(platform="github", official=False)
