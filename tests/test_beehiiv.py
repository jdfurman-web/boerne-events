from unittest.mock import Mock

import requests

import db


API_KEY = "test-beehiiv-key"
PUBLICATION_ID = "pub_test_123"
EXPECTED_URL = f"https://api.beehiiv.com/v2/publications/{PUBLICATION_ID}/subscriptions"
EXPECTED_BODY = {
    "email": "picks@example.com",
    "reactivate_existing": True,
    "send_welcome_email": True,
    "utm_source": "hillcountrybeat.com",
}


def _enable_beehiiv(monkeypatch, api_key=API_KEY, publication_id=PUBLICATION_ID):
    monkeypatch.setenv("BEEHIIV_API_KEY", api_key)
    monkeypatch.setenv("BEEHIIV_PUBLICATION_ID", publication_id)


def _saved_subscriber(email="picks@example.com"):
    return db.query_one("SELECT email, created_at FROM subscribers WHERE email = ?", (email,))


def test_valid_subscribe_saves_locally_and_posts_to_beehiiv(client, monkeypatch):
    _enable_beehiiv(monkeypatch, api_key=f"  {API_KEY}  ", publication_id=f" {PUBLICATION_ID} ")
    posted = Mock(status_code=201)
    mock_post = Mock(return_value=posted)
    monkeypatch.setattr("app.requests.post", mock_post)

    response = client.post("/subscribe", data={"email": "Picks@Example.com"}, follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"].startswith("/?flash=")
    row = _saved_subscriber()
    assert row is not None
    assert row["email"] == "picks@example.com"
    assert row["created_at"]
    mock_post.assert_called_once()
    args, kwargs = mock_post.call_args
    assert args[0] == EXPECTED_URL
    assert kwargs["headers"]["Authorization"] == f"Bearer {API_KEY}"
    assert kwargs["headers"]["Content-Type"] == "application/json"
    assert kwargs["json"] == EXPECTED_BODY
    assert kwargs["timeout"] == 5


def test_invalid_email_and_honeypot_do_not_call_beehiiv(client, monkeypatch):
    _enable_beehiiv(monkeypatch)
    mock_post = Mock()
    monkeypatch.setattr("app.requests.post", mock_post)

    bad = client.post("/subscribe", data={"email": "not-an-email"}, follow_redirects=False)
    assert bad.status_code == 303
    honey = client.post(
        "/subscribe",
        data={"email": "picks@example.com", "website": "http://spam.test"},
        follow_redirects=False,
    )
    assert honey.status_code == 303
    mock_post.assert_not_called()
    assert _saved_subscriber() is None
    assert db.query_one("SELECT COUNT(*) AS n FROM subscribers")["n"] == 0


def test_subscribe_without_beehiiv_env_skips_api(client, monkeypatch):
    monkeypatch.delenv("BEEHIIV_API_KEY", raising=False)
    monkeypatch.delenv("BEEHIIV_PUBLICATION_ID", raising=False)
    mock_post = Mock()
    monkeypatch.setattr("app.requests.post", mock_post)

    response = client.post("/subscribe", data={"email": "picks@example.com"}, follow_redirects=False)

    assert response.status_code == 303
    assert _saved_subscriber() is not None
    mock_post.assert_not_called()


def test_beehiiv_timeout_still_saves_and_redirects(client, monkeypatch):
    _enable_beehiiv(monkeypatch)
    mock_post = Mock(side_effect=requests.Timeout("beehiiv timed out"))
    monkeypatch.setattr("app.requests.post", mock_post)

    response = client.post("/subscribe", data={"email": "picks@example.com"}, follow_redirects=False)

    assert response.status_code == 303
    assert "kind=ok" in response.headers["location"]
    assert _saved_subscriber() is not None
    mock_post.assert_called_once()


def test_beehiiv_http_500_still_saves_and_redirects(client, monkeypatch):
    _enable_beehiiv(monkeypatch)
    mock_post = Mock(return_value=Mock(status_code=500))
    monkeypatch.setattr("app.requests.post", mock_post)

    response = client.post("/subscribe", data={"email": "picks@example.com"}, follow_redirects=False)

    assert response.status_code == 303
    assert "kind=ok" in response.headers["location"]
    assert _saved_subscriber() is not None
    mock_post.assert_called_once()
