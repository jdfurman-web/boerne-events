import json
import re

from fastapi.testclient import TestClient

import db
import store


BEACON_SRC = "https://static.cloudflareinsights.com/beacon.min.js"
BEACON_RE = re.compile(
    r"""<script defer src="https://static\.cloudflareinsights\.com/beacon\.min\.js" data-cf-beacon='([^']*)'></script>"""
)


def _boot_client(tmp_path, monkeypatch, token=None):
    db_path = tmp_path / "beacon.db"
    monkeypatch.setenv("HCB_SQLITE", str(db_path))
    monkeypatch.setenv("ADMIN_TOKEN", "test-admin-token")
    monkeypatch.setenv("DISABLE_SCHEDULER", "1")
    monkeypatch.setenv("HCB_DISABLE_SCHEDULER", "1")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    if token is None:
        monkeypatch.delenv("CF_BEACON_TOKEN", raising=False)
    else:
        monkeypatch.setenv("CF_BEACON_TOKEN", token)

    db.SQLITE_PATH = db_path
    db.reset_connections()
    db.init_db()
    store.seed_if_empty()

    import app as appmod

    return TestClient(appmod.app)


def _assert_no_beacon(html: str):
    lowered = html.lower()
    assert "cloudflareinsights" not in lowered
    assert "data-cf-beacon" not in html
    assert "beacon.min.js" not in html
    assert BEACON_SRC not in html


def test_homepage_omits_beacon_without_env(client):
    html = client.get("/").text
    _assert_no_beacon(html)


def test_homepage_omits_beacon_when_token_blank(tmp_path, monkeypatch):
    with _boot_client(tmp_path, monkeypatch, token="   ") as client:
        html = client.get("/").text
    _assert_no_beacon(html)
    db.reset_connections()


def test_homepage_includes_beacon_when_token_set(tmp_path, monkeypatch):
    token = "cf-site-token-abc123"
    with _boot_client(tmp_path, monkeypatch, token=f"  {token}  ") as client:
        html = client.get("/").text
    match = BEACON_RE.search(html)
    assert match, html[html.rfind("<script") :]
    payload = json.loads(match.group(1))
    assert payload == {"token": token}
    assert html.rstrip().endswith("</html>")
    assert html.index(BEACON_SRC) < html.rindex("</body>")
    db.reset_connections()


def test_beacon_token_is_escaped_safely(tmp_path, monkeypatch):
    token = """tok'"</script><script>alert(1)</script>&"""
    with _boot_client(tmp_path, monkeypatch, token=token) as client:
        html = client.get("/").text
    match = BEACON_RE.search(html)
    assert match, html[html.rfind("cloudflareinsights") - 80 :]
    raw_attr = match.group(1)
    assert "</script>" not in raw_attr
    assert "<" not in raw_attr
    assert ">" not in raw_attr
    payload = json.loads(raw_attr)
    assert payload == {"token": token}
    beacon_tag = match.group(0)
    assert beacon_tag.count("<script") == 1
    assert beacon_tag.count("</script>") == 1
    db.reset_connections()
