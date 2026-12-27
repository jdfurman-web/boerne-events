import datetime as dt
import json
import os

import catalog
import db
import store


def _first_slug(client):
    home = client.get("/")
    assert home.status_code == 200
    events = store.upcoming_events()
    assert events
    return events[0]["slug"], events[0]


def test_home_count_excludes_yesterday(client):
    yesterday = (catalog.today_ct() - dt.timedelta(days=1)).isoformat()
    db.execute(
        """INSERT INTO events(slug, date, venue, area, group_name, category, act, time, ticket, source,
           price, description, origin, status, featured, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?, 'scrape', 'live', 0, ?)""",
        ("old-show", yesterday, "Gruene Hall", "Gruene", "Gruene / New Braunfels", "Music",
         "Yesterday Show", "8pm", "", "", "Free", "", store.now_iso()),
    )
    html = client.get("/").text
    upcoming = store.upcoming_events()
    assert "Yesterday Show" not in html
    assert f"{len(upcoming)} upcoming" in html
    assert all(e["date"] >= catalog.today_ct().isoformat() for e in upcoming)


def test_url_filters_persist(client):
    r = client.get("/?when=music&town=boerne&q=market")
    assert r.status_code == 200
    assert 'value="market"' in r.text
    assert "when=music" in r.text
    music = client.get("/?when=free")
    assert music.status_code == 200
    events = catalog.filter_events(store.upcoming_events(), when="free")
    if events:
        assert events[0]["act"] in music.text


def test_event_page_og_jsonld_ics(client):
    slug, event = _first_slug(client)
    page = client.get(f"/event/{slug}")
    assert page.status_code == 200
    assert f'property="og:title" content="{event["act"]} · {event["venue"]}"' in page.text
    assert 'property="og:image"' in page.text
    assert 'name="twitter:card" content="summary_large_image"' in page.text
    assert '"@type": "Event"' in page.text
    assert "</script>" not in page.text.split('application/ld+json">', 1)[1].split("</script>", 1)[0]
    ics = client.get(f"/event/{slug}.ics")
    assert ics.status_code == 200
    assert "BEGIN:VCALENDAR" in ics.text
    assert event["act"] in ics.text


def test_email_signup_dedupe_and_csv(client):
    r = client.post("/subscribe", data={"email": "Picks@Example.com"}, follow_redirects=True)
    assert r.status_code == 200
    again = client.post("/subscribe", data={"email": "picks@example.com"}, follow_redirects=True)
    assert "already" in again.text.lower()
    bad = client.post("/subscribe", data={"email": "not-an-email"}, follow_redirects=True)
    assert "valid email" in bad.text.lower()
    denied = client.get("/admin/subscribers.csv")
    assert denied.status_code == 401
    csv = client.get("/admin/subscribers.csv", headers={"X-Admin-Token": "test-admin-token"})
    assert csv.status_code == 200
    assert "picks@example.com" in csv.text
    assert csv.text.count("picks@example.com") == 1


def test_submission_honeypot_and_moderation(client):
    honey = client.post("/submit", data={
        "title": "Spam Show",
        "date": catalog.today_ct().isoformat(),
        "venue": "Somewhere",
        "town": "Boerne",
        "submitter_email": "bot@example.com",
        "company_website": "http://spam.test",
    }, follow_redirects=False)
    assert honey.status_code == 303
    assert store.pending_submissions() == []

    bad = client.post("/submit", data={"title": "x", "date": "nope", "venue": "", "town": "", "submitter_email": "bad"})
    assert bad.status_code == 400

    ok = client.post("/submit", data={
        "title": "Porch Night",
        "date": catalog.today_ct().isoformat(),
        "start_time": "7pm",
        "venue": "Main Plaza",
        "town": "Boerne",
        "category": "Music",
        "price": "Free",
        "ticket_url": "https://example.com/porch",
        "description": "Acoustic porch set",
        "submitter_email": "band@example.com",
    }, follow_redirects=True)
    assert ok.status_code == 200
    pending = store.pending_submissions()
    assert len(pending) == 1
    home = client.get("/")
    assert "Porch Night" not in home.text

    approve = client.post(
        f"/admin/submissions/{pending[0]['id']}/approve",
        headers={"X-Admin-Token": "test-admin-token"},
        follow_redirects=True,
    )
    assert approve.status_code == 200
    live = client.get("/")
    assert "Porch Night" in live.text
    event = next(e for e in store.upcoming_events() if e["act"] == "Porch Night")
    page = client.get(f"/event/{event['slug']}")
    assert page.status_code == 200
    assert "Main Plaza" in page.text


def test_featured_pick_cap(client):
    events = store.upcoming_events()[:3]
    headers = {"X-Admin-Token": "test-admin-token"}
    for event in events[:2]:
        r = client.post(f"/admin/events/{event['id']}/feature", data={"featured": "1"}, headers=headers, follow_redirects=True)
        assert r.status_code == 200
    third = client.post(f"/admin/events/{events[2]['id']}/feature", data={"featured": "1"}, headers=headers, follow_redirects=True)
    assert "Only two Featured Picks" in third.text
    home = client.get("/")
    assert home.text.count("Featured Pick") >= 2
    assert len(store.featured_events()) == 2


def test_admin_locked_without_token(client, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "")
    r = client.get("/admin")
    assert r.status_code == 503


def test_event_jsonld_escapes_script_breakout(client):
    db.execute(
        """INSERT INTO events(slug, date, venue, area, group_name, category, act, time, ticket, source,
           price, description, origin, status, featured, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?, 'submission', 'live', 0, ?)""",
        (
            "breakout-show",
            catalog.today_ct().isoformat(),
            "Test Hall",
            "Boerne",
            "Boerne",
            "Music",
            'Night </script><script>alert(1)</script>',
            "7pm",
            "https://example.com/show",
            "https://example.com/show",
            "Free",
            'Bring friends</script><img src=x onerror=alert(1)>',
            store.now_iso(),
        ),
    )
    page = client.get("/event/breakout-show")
    assert page.status_code == 200
    block = page.text.split('application/ld+json">', 1)[1].split("</script>", 1)[0]
    assert "</script>" not in block
    assert "<script>alert(1)</script>" not in page.text
    assert "\\u003c/script\\u003e" in block
    assert "Night" in page.text


def test_events_json_upcoming_feed(client):
    response = client.get("/events.json")
    assert response.status_code == 200
    assert "application/json" in response.headers.get("content-type", "")
    payload = response.json()
    assert payload["generated_at"]
    upcoming = store.upcoming_events()
    assert payload["count"] == len(upcoming)
    assert payload["count"] == len(payload["events"])
    assert payload["count"] >= 1
    required = {"slug", "title", "date", "time", "venue", "city", "category", "price", "url", "event_url", "featured"}
    first = payload["events"][0]
    assert required.issubset(first)
    assert first["url"].endswith("/event/" + first["slug"])
    assert all(item["date"] >= catalog.today_ct().isoformat() for item in payload["events"])
    yesterday = (catalog.today_ct() - dt.timedelta(days=1)).isoformat()
    db.execute(
        """INSERT INTO events(slug, date, venue, area, group_name, category, act, time, ticket, source,
           price, description, origin, status, featured, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?, 'scrape', 'live', 0, ?)""",
        ("json-old-show", yesterday, "Gruene Hall", "Gruene", "Gruene / New Braunfels", "Music",
         "JSON Yesterday Show", "8pm", "", "", "Free", "", store.now_iso()),
    )
    refreshed = client.get("/events.json").json()
    titles = [item["title"] for item in refreshed["events"]]
    assert "JSON Yesterday Show" not in titles
    featured_event = upcoming[0]
    store.set_featured(featured_event["id"], True)
    flagged = client.get("/events.json").json()
    match = next(item for item in flagged["events"] if item["slug"] == featured_event["slug"])
    assert match["featured"] is True
    home = client.get("/")
    assert home.status_code == 200
    assert "Weekend Spotlight" in home.text
    assert home.text.count("spot-card") == 3
    assert "Thursday Hill Country Picks" in home.text
    assert "HILL COUNTRY BEAT" in home.text or "Hill Country Beat" in home.text


def test_seo_files(client):
    robots = client.get("/robots.txt")
    assert robots.status_code == 200
    assert "Sitemap:" in robots.text
    sitemap = client.get("/sitemap.xml")
    assert sitemap.status_code == 200
    assert "/venues" in sitemap.text
    assert "/event/" in sitemap.text
    assert client.get("/og.png").status_code == 200
    assert client.get("/og.jpg").status_code == 200
    assert client.get("/favicon.ico").status_code == 200
    assert client.get("/apple-touch-icon.png").status_code == 200
    venues = client.get("/venues")
    assert venues.status_code == 200
    assert "Gruene Hall" in venues.text
