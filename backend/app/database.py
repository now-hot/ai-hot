from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timezone

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    pass


def ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def build_engine(database_url: str | None = None):
    url = database_url or settings.database_url
    connect_args: dict[str, object] = {}
    if url.startswith("sqlite"):
        if url == settings.database_url:
            settings.ensure_sqlite_dir()
        connect_args["check_same_thread"] = False

    eng = create_engine(url, connect_args=connect_args, future=True, pool_pre_ping=True)

    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _set_sqlite_pragmas(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.close()

    return eng


engine = build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def _ensure_incremental_columns(target_engine) -> None:
    """Idempotently add newly introduced columns when upgrading an existing local SQLite/PG database."""
    from sqlalchemy import inspect, text

    inspector = inspect(target_engine)
    existing_tables = set(inspector.get_table_names())
    migrations: list[tuple[str, str, str]] = [
        ("sources", "content_kind", "VARCHAR(24) NOT NULL DEFAULT 'news'"),
        ("sources", "pack_slug", "VARCHAR(64) NOT NULL DEFAULT 'media-research'"),
        ("raw_items", "content_kind", "VARCHAR(24) NOT NULL DEFAULT 'news'"),
        ("raw_items", "discussion_url", "VARCHAR(1024)"),
        ("raw_items", "title_zh", "VARCHAR(512)"),
        ("raw_items", "excerpt_zh", "TEXT"),
        ("events", "content_kind", "VARCHAR(24) NOT NULL DEFAULT 'news'"),
        ("events", "bookmarked", "BOOLEAN NOT NULL DEFAULT 0" if target_engine.dialect.name == "sqlite" else "BOOLEAN NOT NULL DEFAULT FALSE"),
        ("events", "is_read", "BOOLEAN NOT NULL DEFAULT 0" if target_engine.dialect.name == "sqlite" else "BOOLEAN NOT NULL DEFAULT FALSE"),
        ("events", "deep_brief_json", "JSON"),
        ("events", "deep_article_json", "JSON"),
        ("digests", "period_type", "VARCHAR(24) NOT NULL DEFAULT 'daily'"),
        ("monitored_accounts", "connector_state_json", "JSON"),
    ]
    with target_engine.begin() as conn:
        for table_name, col_name, col_ddl in migrations:
            if table_name not in existing_tables:
                continue
            cols = {c["name"] for c in inspector.get_columns(table_name)}
            if col_name not in cols:
                conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_ddl}"))


def init_db(target_engine=None) -> None:
    from app import models  # noqa: F401

    eng = target_engine or engine
    Base.metadata.create_all(bind=eng)
    _ensure_incremental_columns(eng)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
