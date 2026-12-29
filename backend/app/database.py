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

    engine_kwargs: dict[str, object] = {
        "connect_args": connect_args,
        "future": True,
        "pool_pre_ping": True,
    }
    if not url.startswith("sqlite"):
        # Defense-in-depth PostgreSQL timeouts prevent any cross-coroutine lock wait
        # or abandoned idle transaction from ever wedging a single-loop worker.
        connect_args["options"] = (
            "-c lock_timeout=15000 "
            "-c idle_in_transaction_session_timeout=60000 "
            "-c statement_timeout=120000"
        )
        engine_kwargs.update(
            pool_size=max(2, settings.db_pool_size),
            max_overflow=max(4, settings.db_max_overflow),
            pool_recycle=1800,
            pool_timeout=15,
        )

    eng = create_engine(url, **engine_kwargs)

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


def _ensure_performance_indexes(target_engine) -> None:
    """Idempotently add composite indexes for hot list, timeline, brief, and stream queries."""
    from sqlalchemy import inspect, text

    inspector = inspect(target_engine)
    existing_tables = set(inspector.get_table_names())
    is_pg = target_engine.dialect.name == "postgresql"
    index_specs: list[tuple[str, str, str]] = [
        ("events", "ix_events_kind_activity", "content_kind, last_activity_at DESC" if is_pg else "content_kind, last_activity_at"),
        ("events", "ix_events_kind_imp_act", "content_kind, importance_score DESC, last_activity_at DESC" if is_pg else "content_kind, importance_score, last_activity_at"),
        ("events", "ix_events_act_heat", "last_activity_at DESC, heat_score DESC" if is_pg else "last_activity_at, heat_score"),
        ("express_posts", "ix_express_ai_pub", "is_ai_relevant, published_at DESC" if is_pg else "is_ai_relevant, published_at"),
        ("raw_items", "ix_raw_items_kind_pub", "content_kind, published_at DESC" if is_pg else "content_kind, published_at"),
        ("fetch_runs", "ix_fetch_runs_finished_at", "finished_at DESC" if is_pg else "finished_at"),
    ]
    existing_idx_by_table: dict[str, set[str]] = {}
    for table_name in {t for t, _, _ in index_specs}:
        if table_name in existing_tables:
            existing_idx_by_table[table_name] = {
                str(idx.get("name") or "") for idx in inspector.get_indexes(table_name)
            }
    missing_specs = [
        (table_name, idx_name, cols_sql)
        for table_name, idx_name, cols_sql in index_specs
        if table_name in existing_tables and idx_name not in existing_idx_by_table.get(table_name, set())
    ]
    if not missing_specs:
        return
    with target_engine.begin() as conn:
        for table_name, idx_name, cols_sql in missing_specs:
            conn.execute(text(f"CREATE INDEX IF NOT EXISTS {idx_name} ON {table_name} ({cols_sql})"))


def init_db(target_engine=None) -> None:
    from app import models  # noqa: F401

    eng = target_engine or engine
    Base.metadata.create_all(bind=eng)
    _ensure_incremental_columns(eng)
    _ensure_performance_indexes(eng)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
