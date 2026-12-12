from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.database import build_engine, get_db, init_db
from app.main import app
from app.seed_sources import seed_initial_sources


@pytest.fixture()
def db_session(tmp_path):
    db_file = tmp_path / "test_aihot.db"
    eng = build_engine(f"sqlite:///{db_file}")
    init_db(eng)
    TestingSession = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)
    session = TestingSession()
    seed_initial_sources(session)
    try:
        yield session
    finally:
        session.close()
        eng.dispose()


@pytest.fixture()
def client(db_session, monkeypatch):
    monkeypatch.setattr(settings, "enable_embedded_scheduler", False)
    monkeypatch.setattr(settings, "aihot_mcp_token", "")

    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()
