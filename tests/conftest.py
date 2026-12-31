import os
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

os.environ["DISABLE_SCHEDULER"] = "1"
os.environ["HCB_DISABLE_SCHEDULER"] = "1"
os.environ["ADMIN_TOKEN"] = "test-admin-token"
os.environ["SITE_URL"] = "http://testserver"
os.environ["HCB_PAGE_CACHE"] = "0"
os.environ["HCB_RATE_LIMIT"] = "0"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "test.db"
    monkeypatch.setenv("HCB_SQLITE", str(db_path))
    monkeypatch.setenv("ADMIN_TOKEN", "test-admin-token")
    monkeypatch.setenv("DISABLE_SCHEDULER", "1")
    monkeypatch.setenv("HCB_DISABLE_SCHEDULER", "1")
    monkeypatch.setenv("HCB_PAGE_CACHE", "0")
    monkeypatch.setenv("HCB_RATE_LIMIT", "0")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("BEEHIIV_API_KEY", raising=False)
    monkeypatch.delenv("BEEHIIV_PUBLICATION_ID", raising=False)
    monkeypatch.delenv("CF_BEACON_TOKEN", raising=False)

    import db
    import store
    from fastapi.testclient import TestClient

    db.SQLITE_PATH = db_path
    db.reset_connections()
    db.init_db()
    store.seed_if_empty()

    import app as appmod
    with TestClient(appmod.app) as c:
        yield c
    db.reset_connections()
