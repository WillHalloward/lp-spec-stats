"""Shared fixtures. The database tests run on a throwaway Postgres that lives in
a temp folder, listens on 127.0.0.1 and is stopped when the run ends. A
DATABASE_URL already in the environment is never used."""

import os

import pytest

for var in ("DATABASE_URL", "WCL_CLIENT_ID", "WCL_CLIENT_SECRET", "RAID_HELPER_ACCESS_TOKEN", "ADMIN_TOKEN",
            "LIVE_KEY"):
    os.environ.pop(var, None)


@pytest.fixture(scope="session")
def pg_url(tmp_path_factory):
    import pixeltable_pgserver

    server = pixeltable_pgserver.get_server(tmp_path_factory.mktemp("pg"), cleanup_mode="stop")
    yield server.get_uri()
    server.cleanup()


@pytest.fixture
def conn(pg_url, monkeypatch):
    import db
    import wcl_synthesis

    monkeypatch.setenv("DATABASE_URL", pg_url)
    monkeypatch.setattr(wcl_synthesis, "_zone_cache", None)
    c = db.connect()
    db.ensure_schema(c)
    c.execute("TRUNCATE events, wcl_reports, event_overrides, wcl_report_overrides, live_pages CASCADE")
    c.commit()
    yield c
    c.close()


@pytest.fixture
def client(conn):
    from fastapi.testclient import TestClient

    import serve

    serve._cache.clear()
    serve.live_pages._forget()
    serve.live_pages._drawn.clear()
    serve.live_pages._wrong.clear()
    serve.admin._wrong.clear()
    return TestClient(serve.app)
