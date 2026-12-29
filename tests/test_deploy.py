import os
import pathlib

import yaml

import db
import store


ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_health_returns_ok_and_checks_database(client):
    response = client.get("/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["database"] == "ok"
    assert payload["upcoming"] >= 1
    alias = client.get("/healthz")
    assert alias.status_code == 200
    assert alias.json()["status"] == "ok"


def test_first_boot_seed_is_idempotent(tmp_path, monkeypatch):
    db_path = tmp_path / "fresh.db"
    monkeypatch.setenv("HCB_SQLITE", str(db_path))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    db.SQLITE_PATH = db_path
    db.reset_connections()
    db.init_db()

    empty = db.query_one("SELECT COUNT(*) AS n FROM events")
    assert int(empty["n"]) == 0
    assert store.seed_if_empty() is True
    first = db.query_one("SELECT COUNT(*) AS n FROM events")
    assert int(first["n"]) > 0

    db.init_db()
    assert store.seed_if_empty() is False
    second = db.query_one("SELECT COUNT(*) AS n FROM events")
    assert int(second["n"]) == int(first["n"])
    db.reset_connections()


def test_postgres_url_normalization():
    assert db.normalize_database_url("postgres://hillcountrybeat:secret@db.internal:5432/hillcountrybeat") == (
        "postgresql://hillcountrybeat:secret@db.internal:5432/hillcountrybeat"
    )
    already = "postgresql://hillcountrybeat:secret@db.internal:5432/hillcountrybeat"
    assert db.normalize_database_url(already) == already
    assert db.normalize_database_url(
        "postgresql+psycopg://hillcountrybeat:secret@localhost:5432/hillcountrybeat"
    ) == already.replace("db.internal:5432", "localhost:5432")
    assert "psycopg" in (ROOT / "requirements.txt").read_text(encoding="utf-8")


def test_using_postgres_accepts_both_schemes(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgres://user:pass@localhost:5432/hillcountrybeat")
    assert db.using_postgres() is True
    assert db.database_url().startswith("postgresql://")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@localhost:5432/hillcountrybeat")
    assert db.using_postgres() is True
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert db.using_postgres() is False


def test_scheduler_disabled_during_pytest_and_flag(monkeypatch):
    import app as appmod

    monkeypatch.setenv("DISABLE_SCHEDULER", "1")
    assert appmod.scheduler_enabled() is False
    monkeypatch.delenv("DISABLE_SCHEDULER", raising=False)
    monkeypatch.setenv("HCB_DISABLE_SCHEDULER", "1")
    assert appmod.scheduler_enabled() is False
    monkeypatch.delenv("HCB_DISABLE_SCHEDULER", raising=False)
    # pytest is imported in this process, so the daily loop stays off.
    assert appmod.scheduler_enabled() is False
    assert appmod.SCHEDULER_HOUR == 6
    assert appmod.SCHEDULER_MINUTE == 0
    assert appmod.SCHEDULER_TZ == "America/Chicago"
    assert appmod.start_scheduler() is None


def test_startup_refresh_runs_when_last_refresh_missing_or_stale():
    import datetime as dt

    import app as appmod
    import catalog

    now = dt.datetime(2026, 12, 29, 12, 0, tzinfo=catalog.CT)
    missing, missing_reason = appmod.startup_refresh_decision(None, now=now)
    assert missing is True
    assert "missing" in missing_reason
    empty, empty_reason = appmod.startup_refresh_decision("  ", now=now)
    assert empty is True
    assert "missing" in empty_reason
    stale_stamp = (now - dt.timedelta(minutes=90)).isoformat(timespec="seconds")
    stale, stale_reason = appmod.startup_refresh_decision(stale_stamp, now=now)
    assert stale is True
    assert "90 minutes old" in stale_reason


def test_startup_refresh_skips_when_last_refresh_is_fresh():
    import datetime as dt

    import app as appmod
    import catalog

    now = dt.datetime(2026, 12, 29, 12, 0, tzinfo=catalog.CT)
    fresh_stamp = (now - dt.timedelta(minutes=12)).isoformat(timespec="seconds")
    should_run, reason = appmod.startup_refresh_decision(fresh_stamp, now=now)
    assert should_run is False
    assert "12 minutes old" in reason
    assert "threshold 60" in reason


def test_startup_refresh_skips_when_disable_flag_set():
    import datetime as dt

    import app as appmod
    import catalog

    now = dt.datetime(2026, 12, 29, 12, 0, tzinfo=catalog.CT)
    should_run, reason = appmod.startup_refresh_decision(
        None, now=now, startup_disabled=True
    )
    assert should_run is False
    assert "DISABLE_STARTUP_REFRESH" in reason


def test_startup_refresh_skips_when_scheduler_disabled():
    import datetime as dt

    import app as appmod
    import catalog

    now = dt.datetime(2026, 12, 29, 12, 0, tzinfo=catalog.CT)
    should_run, reason = appmod.startup_refresh_decision(
        None, now=now, scheduler_on=False
    )
    assert should_run is False
    assert "scheduler disabled" in reason


def test_schedule_startup_refresh_skips_under_pytest(monkeypatch, caplog):
    import logging

    import app as appmod

    monkeypatch.setattr(store, "refresh_scrapers", lambda: (_ for _ in ()).throw(AssertionError("network scrape")))
    with caplog.at_level(logging.INFO, logger="hillcountrybeat"):
        scheduled = appmod.schedule_startup_refresh()
    assert scheduled is False
    assert appmod._scheduler is None
    assert any("startup refresh skipped" in rec.message for rec in caplog.records)


def test_refresh_errors_do_not_raise(monkeypatch):
    import app as appmod

    def boom():
        raise RuntimeError("feed exploded")

    monkeypatch.setattr(store, "refresh_scrapers", boom)
    result = appmod.run_refresh()
    assert result["ok"] is False
    assert "feed exploded" in result["error"]


def test_render_blueprint_has_required_fields():
    spec = yaml.safe_load((ROOT / "render.yaml").read_text(encoding="utf-8"))
    database = spec["databases"][0]
    assert database["name"] == "hillcountrybeat-db"
    assert database["databaseName"] == "hillcountrybeat"
    assert database["user"] == "hillcountrybeat"
    assert database["plan"] == "basic-256mb"

    service = spec["services"][0]
    assert service["type"] == "web"
    assert service["name"] == "hillcountrybeat"
    assert service["runtime"] == "python"
    assert service["plan"] == "starter"
    assert service["branch"] == "main"
    assert service["autoDeploy"] is True
    assert service["healthCheckPath"] == "/health"
    assert service["buildCommand"] == "pip install -r requirements.txt"
    assert "uvicorn" in service["startCommand"]
    assert "0.0.0.0" in service["startCommand"]
    assert "$PORT" in service["startCommand"]

    env = {item["key"]: item for item in service["envVars"]}
    assert env["SITE_URL"]["value"] == "https://hillcountrybeat.com"
    assert env["ADMIN_TOKEN"]["generateValue"] is True
    assert env["DATABASE_URL"]["fromDatabase"] == {
        "name": "hillcountrybeat-db",
        "property": "connectionString",
    }
    assert env["PYTHON_VERSION"]["value"] == "3.12.8"
    assert env["TZ"]["value"] == "America/Chicago"
    assert env["BEEHIIV_API_KEY"]["sync"] is False
    assert env["BEEHIIV_PUBLICATION_ID"]["sync"] is False
    assert os.environ.get("DISABLE_SCHEDULER") == "1"
