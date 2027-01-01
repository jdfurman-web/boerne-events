import datetime as dt
import json
import os
from html import unescape
from urllib.parse import quote

import catalog
import db
import store


def _first_slug(client):
    home = client.get("/")
    assert home.status_code == 200
    events = store.upcoming_events()
    assert events
    return events[0]["slug"], events[0]


def test_homepage_tagline_and_meta_description(client):
    tagline = "Your Texas Hill Country live music and events guide, in one place."
    home = client.get("/")
    assert home.status_code == 200
    html = home.text
    assert f"<h1>{tagline}</h1>" in html
    assert f'<meta name="description" content="{tagline}">' not in html
    lowered = html.lower()
    assert "what's on in the hills" not in lowered
    assert "what’s on in the hills" not in lowered
    assert "upcoming live music, markets, and weekends across the texas hill country." not in lowered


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
        assert events[0]["act"] in unescape(music.text)


def test_event_page_og_jsonld_ics(client):
    slug, event = _first_slug(client)
    page = client.get(f"/event/{slug}")
    assert page.status_code == 200
    assert f'property="og:title" content="{event["act"]} · {event["venue"]}"' in unescape(page.text)
    assert 'property="og:image"' in page.text
    assert 'name="twitter:card" content="summary_large_image"' in page.text
    assert '"@type": "MusicEvent"' in page.text or '"@type": "Event"' in page.text
    assert "</script>" not in page.text.split('application/ld+json">', 1)[1].split("</script>", 1)[0]
    ics = client.get(f"/event/{slug}.ics")
    assert ics.status_code == 200
    assert "BEGIN:VCALENDAR" in ics.text
    assert event["act"] in ics.text


def test_get_subscribe_redirects_to_signup_form(client):
    r = client.get("/subscribe", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "/#thursday-picks"
    head = client.head("/subscribe", follow_redirects=False)
    assert head.status_code == 302
    assert head.headers["location"] == "/#thursday-picks"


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


def _jsonld_blocks(html):
    blocks = []
    marker = 'application/ld+json">'
    rest = html
    while marker in rest:
        rest = rest.split(marker, 1)[1]
        raw, rest = rest.split("</script>", 1)
        blocks.append(json.loads(raw))
    return blocks


def test_social_handles_footer_and_org_jsonld(client):
    x_url = "https://x.com/HillCountryBeat"
    facebook_url = "https://www.facebook.com/HillCountryBeat"
    instagram_url = "https://www.instagram.com/hillcountrybeat"
    for path in ("/", "/venues", "/submit", "/sponsor"):
        response = client.get(path)
        assert response.status_code == 200
        html = response.text
        footer = html.split("<footer", 1)[1].split("</footer>", 1)[0]
        assert f'href="{x_url}"' in footer
        assert f'href="{facebook_url}"' in footer
        assert f'href="{instagram_url}"' in footer
        assert footer.count('target="_blank"') >= 3
        assert footer.count('rel="noopener"') >= 3
        assert 'name="twitter:site" content="@HillCountryBeat"' in html
        org = next(block for block in _jsonld_blocks(html) if block.get("@type") == "Organization")
        assert org["name"] == "Hill Country Beat"
        assert org["url"] == "https://hillcountrybeat.com"
        assert org["logo"] == "https://hillcountrybeat.com/static/icon-512.png"
        assert org["email"] == "info@hillcountrybeat.com"
        assert x_url in org["sameAs"]
        assert facebook_url in org["sameAs"]
        assert instagram_url in org["sameAs"]
        assert "https://x.com/hillcountrybeat" not in html
        assert "https://instagram.com/hillcountrybeat" not in html
        assert "https://facebook.com/hillcountrybeat" not in html


def test_public_contact_email(client):
    old_email = "hello@" + "hillcountrybeat.com"
    new_email = "info@hillcountrybeat.com"
    for path in ("/", "/sponsor", "/submit", "/venues"):
        response = client.get(path)
        assert response.status_code == 200
        html = response.text
        assert new_email in html
        assert f"mailto:{new_email}" in html
        assert old_email not in html.lower()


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


def test_brand_icons_and_share_card(client):
    favicon = client.get("/favicon.ico")
    assert favicon.status_code == 200
    assert favicon.content[:4] == b"\x00\x00\x01\x00"
    for path in (
        "/static/favicon-32x32.png",
        "/static/apple-touch-icon.png",
        "/static/icon-512.png",
        "/static/og-image.jpg",
        "/static/hero-banner.webp",
        "/static/hero-banner.jpg",
        "/static/icon-96.webp",
    ):
        response = client.get(path)
        assert response.status_code == 200, path
        assert response.content, path

    home = client.get("/")
    assert home.status_code == 200
    html = home.text
    assert 'property="og:image"' in html
    assert "/static/og-image.jpg" in html
    assert 'property="og:image:width" content="1200"' in html
    assert 'property="og:image:height" content="630"' in html
    assert 'name="twitter:card" content="summary_large_image"' in html
    assert 'name="twitter:image"' in html
    assert 'rel="icon"' in html
    assert 'rel="shortcut icon"' in html
    assert 'rel="apple-touch-icon"' in html
    assert "/static/favicon-32x32.png" in html
    assert "/static/apple-touch-icon.png" in html
    assert "/static/hero-banner.webp" in html
    assert "hero-banner.jpg" in html

    slug, _event = _first_slug(client)
    event_page = client.get(f"/event/{slug}")
    assert event_page.status_code == 200
    assert "/static/og-image.jpg" in event_page.text
    assert "/static/og.png" not in event_page.text
    assert "/favicon.ico?v=20261228" in html
    assert "/static/favicon-32x32.png?v=20261228" in html
    assert "/static/apple-touch-icon.png?v=20261228" in html
    assert "/static/icon-512.png?v=20261228" in html


def test_favicon_and_icon_routes_content_types(client):
    expected = {
        "/favicon.ico": "image/x-icon",
        "/apple-touch-icon.png": "image/png",
        "/static/favicon-32x32.png": "image/png",
        "/static/apple-touch-icon.png": "image/png",
        "/static/icon-96.png": "image/png",
        "/static/icon-96.webp": "image/webp",
        "/static/icon-512.png": "image/png",
        "/og.png": "image/png",
        "/og.jpg": "image/jpeg",
        "/static/og-image.jpg": "image/jpeg",
    }
    for path, content_type in expected.items():
        response = client.get(path)
        assert response.status_code == 200, path
        assert content_type in response.headers.get("content-type", ""), path
        assert response.content, path
    favicon = client.get("/favicon.ico")
    assert favicon.content[:4] == b"\x00\x00\x01\x00"


def test_public_venues_directory_hides_scraper_health(client):
    db.execute(
        "UPDATE venue_health SET status = ?, error = ? WHERE venue = ?",
        ("error", "blocked by bot challenge (403) secret-scrape-detail", "Gruene Hall"),
    )
    db.execute(
        "UPDATE venue_health SET status = ?, error = ? WHERE venue = ?",
        ("fallback", "site unavailable (403)", "Tapatio Springs Resort"),
    )
    response = client.get("/venues")
    assert response.status_code == 200
    html = response.text
    visible = unescape(html)
    rows = store.public_venue_rows()
    assert rows
    for row in rows:
        assert row["venue"] in visible
        assert row["town"] in visible
        label = "show" if row["count"] == 1 else "shows"
        assert f'{row["count"]} upcoming {label}' in visible
        href = row.get("directory_href") or f'/?q={quote(row["venue"], safe="")}'
        assert href in html
        if row["website"]:
            assert row["website"] in visible
        assert row["address"] in visible
        assert "Google Maps" in visible
        assert "Apple Maps" in visible
        assert "Waze" in visible
        assert row["google_maps"].replace("&", "&amp;") in html or row["google_maps"] in html
        assert row["apple_maps"] in html
        assert row["waze"].replace("&", "&amp;") in html or row["waze"] in html
    assert 'target="_blank"' in html
    assert 'rel="noopener"' in html
    assert ">Website<" in html
    assert "theboernelife.com" not in html
    assert "comfortchamber.com" not in html
    assert "prekindle.com" not in html
    assert "https://gruenehall.com/" in html
    assert "https://www.thebevyhotel.com/" in html
    assert "https://www.dodgingduck.com" in html
    assert "https://liveatfloores.com/" in html
    lowered = html.lower()
    for banned in (
        "health shows",
        "scrape",
        "scraper",
        "cache",
        "blocked",
        "fallback",
        "status.ok",
        'class="status',
        "blocked by bot challenge",
        "site unavailable (403)",
        "secret-scrape-detail",
        "httpsconnectionpool",
    ):
        assert banned not in lowered
    assert ">error<" not in lowered
    assert ">ok<" not in lowered
    calendar = client.get("/?q=Gruene Hall", follow_redirects=False)
    assert calendar.status_code == 301
    assert calendar.headers["location"].startswith("/venues/gruene-hall")
    landed = client.get("/venues/gruene-hall")
    assert landed.status_code == 200
    assert "Gruene Hall" in landed.text


def test_admin_shows_venue_health_table(client):
    db.execute(
        "UPDATE venue_health SET status = ?, error = ? WHERE venue = ?",
        ("error", "blocked by bot challenge (403) secret-scrape-detail", "Gruene Hall"),
    )
    db.execute(
        "UPDATE venue_health SET status = ?, error = ? WHERE venue = ?",
        ("fallback", "site unavailable (403)", "Tapatio Springs Resort"),
    )
    denied = client.get("/admin")
    assert denied.status_code == 401
    assert "secret-scrape-detail" not in denied.text
    assert "blocked by bot challenge" not in denied.text

    response = client.get("/admin", headers={"X-Admin-Token": "test-admin-token"})
    assert response.status_code == 200
    html = response.text
    assert "Venue health" in html
    assert "<table" in html
    assert "Gruene Hall" in html
    assert "Tapatio Springs Resort" in html
    assert "Gruene / New Braunfels" in html
    assert "Boerne" in html
    assert 'class="status error"' in html
    assert 'class="status fallback"' in html
    assert ">error<" in html
    assert ">fallback<" in html
    assert "blocked by bot challenge (403) secret-scrape-detail" in html
    assert "site unavailable (403)" in html
    gruene = next(row for row in store.venue_health_rows() if row["venue"] == "Gruene Hall")
    assert str(gruene["count"]) in html


def test_all_tracked_venues_have_verified_addresses_and_directions():
    import scraper

    assert len(scraper.TRACKED_VENUES) == 39
    for venue in scraper.TRACKED_VENUES:
        place = store.venue_record(venue)
        assert place["address"], venue
        assert place["website"].startswith("http"), venue
        encoded_place = quote(f"{venue}, {place['address']}", safe="")
        encoded_address = quote(place["address"], safe="")
        assert place["google_maps"] == f"https://www.google.com/maps/search/?api=1&query={encoded_place}"
        assert place["apple_maps"] == f"https://maps.apple.com/?q={encoded_place}"
        assert place["waze"] == f"https://waze.com/ul?q={encoded_address}&navigate=yes"
        assert place["source_url"].startswith("http"), venue


def test_event_page_shows_verified_address_and_directions(client):
    event = next(e for e in store.upcoming_events() if e["venue"] == "Gruene Hall")
    page = client.get(f"/event/{event['slug']}")
    assert page.status_code == 200
    html = page.text
    visible = unescape(html)
    place = store.venue_record("Gruene Hall")
    assert place["address"] in visible
    assert "Google Maps" in visible
    assert "Apple Maps" in visible
    assert "Waze" in visible
    assert place["google_maps"].replace("&", "&amp;") in html or place["google_maps"] in html
    assert place["apple_maps"] in html
    assert place["waze"].replace("&", "&amp;") in html or place["waze"] in html
    assert 'target="_blank"' in html
    assert 'rel="noopener"' in html
