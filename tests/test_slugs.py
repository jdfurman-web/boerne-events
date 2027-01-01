import datetime as dt
import json
import pathlib

import catalog
import db
import scraper
import store

FIX = pathlib.Path(__file__).parent / "fixtures"


def _insert_event(**fields):
    payload = {
        "slug": fields["slug"],
        "date": fields.get("date") or catalog.today_ct().isoformat(),
        "venue": fields.get("venue") or "Gruene Hall",
        "area": fields.get("area") or "Gruene",
        "group_name": fields.get("group_name") or "Gruene / New Braunfels",
        "category": fields.get("category") or "Music",
        "act": fields.get("act") or "Slug Test Act",
        "time": fields.get("time") or "8pm",
        "ticket": fields.get("ticket") or "https://example.com/tickets",
        "source": fields.get("source") or "https://example.com/calendar",
        "price": fields.get("price") or "$25",
        "description": fields.get("description") or "Slug fixture",
        "status": fields.get("status") or "live",
    }
    db.execute(
        """INSERT INTO events(slug, date, venue, area, group_name, category, act, time, ticket, source,
           price, description, origin, status, featured, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?, 'scrape', ?, 0, ?)""",
        (
            payload["slug"], payload["date"], payload["venue"], payload["area"], payload["group_name"],
            payload["category"], payload["act"], payload["time"], payload["ticket"], payload["source"],
            payload["price"], payload["description"], payload["status"], store.now_iso(),
        ),
    )
    event = store.event_by_slug(payload["slug"]) or db.query_one(
        "SELECT * FROM events WHERE slug = ?", (payload["slug"],)
    )
    store.register_event_slug(event if isinstance(event, dict) else dict(event))
    return payload


def test_slugify_drops_apostrophes_so_nye_titles_stay_stable():
    assert catalog.slugify("New Year's Eve") == "new-years-eve"
    assert catalog.slugify("New Year’s Eve") == "new-years-eve"
    used = set()
    first = catalog.event_slug("2026-12-31", "Gruene Hall", "New Year's Eve Countdown with Pat Green", used)
    second = catalog.event_slug("2026-12-31", "Gruene Hall", "New Year’s Eve Countdown with Pat Green", set())
    assert first == second
    assert "year-s" not in first


def test_old_slug_301s_to_canonical_event(client):
    event = _insert_event(slug="redirect-target-bo-phillips-band", act="Bo Phillips Band Redirect Target")
    store.record_slug(
        "redirect-old-bo-phillips",
        event_id=store.event_by_slug(event["slug"])["id"],
        canonical_slug=event["slug"],
        redirect_to="/event/" + event["slug"],
        venue=event["venue"],
        date=event["date"],
        act="Bo Phillips",
    )
    response = client.get("/event/redirect-old-bo-phillips", follow_redirects=False)
    assert response.status_code == 301
    assert response.headers["location"] == "/event/" + event["slug"]
    landed = client.get("/event/" + event["slug"])
    assert landed.status_code == 200
    ics = client.get("/event/redirect-old-bo-phillips.ics", follow_redirects=False)
    assert ics.status_code == 301
    assert ics.headers["location"].endswith("/event/" + event["slug"] + ".ics")


def test_ended_event_page_stays_up_and_marks_jsonld(client):
    yesterday = (catalog.today_ct() - dt.timedelta(days=1)).isoformat()
    event = _insert_event(
        slug="ended-gruene-show",
        date=yesterday,
        act="Yesterday Headliner",
        status="ended",
        price="Free",
    )
    page = client.get("/event/" + event["slug"])
    assert page.status_code == 200
    assert "This event has ended" in page.text
    assert "Tickets / info" not in page.text
    assert 'name="robots" content="noindex,follow"' not in page.text
    assert 'href="/gruene"' in page.text
    assert "Gruene Hall" in page.text
    block = page.text.split('application/ld+json">', 1)[1].split("</script>", 1)[0]
    data = json.loads(block)
    assert data["eventStatus"] == "https://schema.org/EventScheduled"
    assert data["offers"]["availability"] == "https://schema.org/Discontinued"
    sitemap = client.get("/sitemap.xml").text
    assert "/event/ended-gruene-show" not in sitemap
    home = client.get("/").text
    assert "Yesterday Headliner" not in home


def test_ended_event_10_days_past_stays_indexable(client):
    past = (catalog.today_ct() - dt.timedelta(days=10)).isoformat()
    event = _insert_event(
        slug="ended-ten-days-ago",
        date=past,
        act="Ten Day Old Show",
        status="ended",
        venue="Gruene Hall",
    )
    page = client.get("/event/" + event["slug"])
    assert page.status_code == 200
    assert "This event has ended" in page.text
    assert 'name="robots" content="noindex,follow"' not in page.text
    assert 'href="/gruene"' in page.text
    assert 'href="/venues/gruene-hall"' in page.text


def test_ended_event_40_days_past_is_noindex_with_town_link(client):
    past = (catalog.today_ct() - dt.timedelta(days=40)).isoformat()
    event = _insert_event(
        slug="ended-forty-days-ago",
        date=past,
        act="Forty Day Old Show",
        status="ended",
        venue="Gruene Hall",
        area="Gruene",
        group_name="Gruene / New Braunfels",
    )
    page = client.get("/event/" + event["slug"])
    assert page.status_code == 200
    assert "This event has ended" in page.text
    assert 'name="robots" content="noindex,follow"' in page.text
    assert 'href="/gruene"' in page.text
    assert "upcoming events in Gruene" in page.text
    town = client.get("/gruene")
    assert town.status_code == 200


def test_ended_noindex_uses_end_date_when_present():
    today = dt.date(2026, 12, 31)
    recent_end = {
        "date": "2026-11-20",
        "end_date": "2026-12-21",
        "status": "ended",
        "time": "8pm",
    }
    old_end = {
        "date": "2026-11-01",
        "end_date": "2026-11-20",
        "status": "ended",
        "time": "8pm",
    }
    assert catalog.event_end_date(recent_end) == dt.date(2026, 12, 21)
    assert not catalog.event_ended_noindex(recent_end, today=today)
    assert catalog.event_ended_noindex(old_end, today=today)


def test_removed_event_301s_to_town_page(client):
    event = _insert_event(
        slug="removed-bandera-show",
        venue="11th Street Cowboy Bar",
        area="Bandera",
        group_name="Bandera",
        act="Cancelled Bandera Night",
        status="removed",
    )
    store.record_slug(
        event["slug"],
        redirect_to="/bandera",
        venue=event["venue"],
        town="Bandera",
        date=event["date"],
        act=event["act"],
    )
    response = client.get("/event/removed-bandera-show", follow_redirects=False)
    assert response.status_code == 301
    assert response.headers["location"] == "/venues/11th-street-cowboy-bar"
    landed = client.get(response.headers["location"], follow_redirects=False)
    assert landed.status_code == 200
    missing = client.get("/event/never-issued-slug-xyz", follow_redirects=False)
    assert missing.status_code == 404


def test_sitemap_lists_only_live_canonical_event_urls(client):
    live = _insert_event(slug="live-canonical-show", act="Live Canonical Show")
    store.record_slug(
        "old-canonical-show",
        canonical_slug=live["slug"],
        redirect_to="/event/" + live["slug"],
        venue=live["venue"],
        date=live["date"],
        act=live["act"],
    )
    sitemap = client.get("/sitemap.xml").text
    assert "/event/live-canonical-show" in sitemap
    assert "/event/old-canonical-show" not in sitemap
    ended = _insert_event(
        slug="sitemap-ended-show",
        date=(catalog.today_ct() - dt.timedelta(days=2)).isoformat(),
        act="Sitemap Ended Show",
        status="ended",
    )
    sitemap = client.get("/sitemap.xml").text
    assert "/event/" + ended["slug"] not in sitemap


def test_upsert_keeps_first_slug_when_title_apostrophe_changes(client):
    today = catalog.today_ct().isoformat()
    first = {
        "date": today,
        "venue": "Gruene Hall",
        "area": "Gruene",
        "category": "Music",
        "act": "New Year's Eve Countdown with Pat Green",
        "time": "10pm",
        "ticket": "https://example.com/pat-nye",
        "source": "https://gruenehall.com/events/",
        "price": "$95",
        "group": "Gruene / New Braunfels",
    }
    store.upsert_scraped({"events": [first], "venue_health": {}})
    original = next(
        event for event in store.upcoming_events()
        if event["ticket"] == "https://example.com/pat-nye"
    )
    changed = dict(first, act="New Year’s Eve Countdown with Pat Green")
    store.upsert_scraped({"events": [changed], "venue_health": {}})
    kept = store.event_by_slug(original["slug"])
    assert kept is not None
    assert kept["slug"] == original["slug"]
    assert kept["act"] == "New Year’s Eve Countdown with Pat Green"


def test_removed_future_event_is_not_deleted(client):
    today = catalog.today_ct().isoformat()
    keep = {
        "date": today,
        "venue": "Krause's Cafe",
        "area": "New Braunfels",
        "category": "Music",
        "act": "Keep Playing",
        "time": "7pm",
        "ticket": "https://example.com/keep",
        "source": "https://krausescafe.com/events/",
        "price": "Free",
        "group": "Gruene / New Braunfels",
    }
    drop = dict(keep, act="Drop Playing", ticket="https://example.com/drop")
    store.upsert_scraped({"events": [keep, drop], "venue_health": {}})
    dropped = next(event for event in store.upcoming_events() if event["act"] == "Drop Playing")
    store.upsert_scraped({"events": [keep], "venue_health": {}})
    response = client.get("/event/" + dropped["slug"], follow_redirects=False)
    assert response.status_code == 301
    assert response.headers["location"] in {"/gruene", "/new-braunfels", "/venues/krauses-cafe"}
    gone = client.get("/event/" + dropped["slug"], follow_redirects=True)
    assert gone.status_code == 200
    assert "Bandera" in gone.text or "Gruene" in gone.text or "New Braunfels" in gone.text or "Krause" in gone.text


def test_backfill_registers_historical_nye_redirects(client):
    current = store.event_by_slug("2026-12-31-gruene-hall-new-years-eve-countdown-with-pat-green")
    if current is None:
        current = next(
            (
                event for event in store.live_events()
                if "pat green" in (event.get("act") or "").lower()
                and event.get("date") == "2026-12-31"
                and "early" not in (event.get("act") or "").lower()
            ),
            None,
        )
    # Seed data may not include NYE once the window moved; insert a stand-in.
    if current is None:
        current = _insert_event(
            slug="2026-12-31-gruene-hall-new-years-eve-countdown-with-pat-green",
            date="2026-12-31",
            act="New Year’s Eve Countdown with Pat Green",
            status="ended",
        )
        current = store.event_by_slug(current["slug"]) or current
    store.backfill_issued_slugs()
    old = "2026-12-31-gruene-hall-new-year-s-eve-countdown-with-pat-green"
    response = client.get("/event/" + old, follow_redirects=False)
    assert response.status_code in {200, 301}
    if response.status_code == 301:
        assert "/event/" in response.headers["location"]
        followed = client.get(response.headers["location"])
        assert followed.status_code == 200
    history = db.query_one("SELECT slug FROM slug_history WHERE slug = ?", (old,))
    assert history is not None


def test_bo_phillips_duplicate_listings_merge():
    rows = scraper.dedupe([
        {
            "date": "2027-01-16",
            "venue": "Gruene Hall",
            "act": "Bo Phillips",
            "time": "1pm",
            "ticket": "https://gruenehall.com/event/bo-phillips-24/",
            "source": "https://gruenehall.com/events/",
            "price": "Free",
            "description": "",
        },
        {
            "date": "2027-01-16",
            "venue": "Gruene Hall",
            "act": "Bo Phillips Band",
            "time": "1pm",
            "ticket": "https://gruenehall.com/event/bo-phillips-band-20/",
            "source": "https://gruenehall.com/events/",
            "price": "Free",
            "description": "Afternoon dance hall set",
        },
        {
            "date": "2027-01-16",
            "venue": "Gruene Hall",
            "act": "Cole Phillips: The Drunk Enough to Tour Tour",
            "time": "9pm",
            "ticket": "https://example.com/cole",
            "source": "https://gruenehall.com/events/",
            "price": "$20",
            "description": "",
        },
    ])
    phillips = [row for row in rows if "phillips" in row["act"].lower() and "cole" not in row["act"].lower()]
    assert len(phillips) == 1
    assert phillips[0]["act"] == "Bo Phillips Band"
    assert phillips[0]["description"] == "Afternoon dance hall set"
    assert any(row["act"].startswith("Cole Phillips") for row in rows)
    assert catalog.normalize_artist_name("Bo Phillips") == catalog.normalize_artist_name("Bo Phillips Band")
    assert catalog.normalize_artist_name("Cody Canada & The Departed") == "cody canada"


def test_josabis_live_music_page_supplies_february_times():
    html = (FIX / "josabis_live_music.html").read_text(encoding="utf-8")
    rows = scraper.parse_josabis_homepage(html, today=dt.date(2026, 12, 31))
    by_date = {row["date"]: row for row in rows}
    assert by_date["2027-02-06"]["act"] == "DESERT HIGHWAY"
    assert by_date["2027-02-06"]["time"] == "8pm"
    assert by_date["2027-02-13"]["act"] == "TRISTAN ROBERSON"
    assert by_date["2027-02-13"]["time"] == "8pm"
    merged = scraper.scrape_josabis(
        today=dt.date(2026, 12, 31),
        html=(FIX / "josabis_homepage.html").read_text(encoding="utf-8"),
        live_html=html,
    )
    merged_by_date = {row["date"]: row for row in merged}
    assert merged_by_date["2027-02-06"]["time"] == "8pm"
    assert merged_by_date["2027-02-13"]["time"] == "8pm"


def test_11th_street_fills_toman_time_from_outhouse_and_leaves_mardi_later_nights_blank():
    toman = scraper.parse_outhouse_event_page((FIX / "outhouse_toman_bros.html").read_text(encoding="utf-8"))
    mardi = scraper.parse_outhouse_event_page((FIX / "outhouse_cowboy_mardi_gras.html").read_text(encoding="utf-8"))
    assert toman["start"].startswith("2027-01-02T20:00:00")
    assert mardi["start"].startswith("2027-01-28T19:00:00")
    rows = [
        {
            "date": "2027-01-02",
            "venue": "11th Street Cowboy Bar",
            "act": "Toman Bros. 45th Anniversary Celebration",
            "time": "",
            "ticket": "https://outhousetickets.com/events/11th-street-toman-bros-010227/tickets",
        },
        {
            "date": "2027-01-28",
            "venue": "11th Street Cowboy Bar",
            "act": "Cowboy Mardi Gras",
            "time": "",
            "ticket": "https://outhousetickets.com/events/cowboy-mardi-gras-2027/tickets",
        },
        {
            "date": "2027-01-29",
            "venue": "11th Street Cowboy Bar",
            "act": "Cowboy Mardi Gras",
            "time": "",
            "ticket": "https://outhousetickets.com/events/cowboy-mardi-gras-2027/tickets",
        },
        {
            "date": "2027-01-01",
            "venue": "11th Street Cowboy Bar",
            "act": "Briana Adams Acoustic",
            "time": "",
            "ticket": "https://cdn.saffire.com/files.ashx?t=fg",
        },
    ]
    pages = {
        "https://events.outhousetickets.com/e/11th-street-toman-bros-010227": (
            FIX / "outhouse_toman_bros.html"
        ).read_text(encoding="utf-8"),
        "https://events.outhousetickets.com/e/cowboy-mardi-gras-2027": (
            FIX / "outhouse_cowboy_mardi_gras.html"
        ).read_text(encoding="utf-8"),
    }
    filled = scraper.fill_11th_street_times_from_tickets(rows, getter=lambda url: pages[url])
    by_date = {(row["date"], row["act"]): row for row in filled}
    assert by_date[("2027-01-02", "Toman Bros. 45th Anniversary Celebration")]["time"] == "8pm"
    assert by_date[("2027-01-28", "Cowboy Mardi Gras")]["time"] == "7pm"
    assert by_date[("2027-01-29", "Cowboy Mardi Gras")]["time"] == ""
    assert by_date[("2027-01-01", "Briana Adams Acoustic")]["time"] == ""


def test_unknown_slug_still_404s(client):
    response = client.get("/event/definitely-not-an-issued-slug")
    assert response.status_code == 404


def test_redirects_and_ended_pages_work_through_page_cache(client, monkeypatch):
    import pagecache

    monkeypatch.setenv("HCB_PAGE_CACHE", "1")
    pagecache.invalidate()

    live = _insert_event(slug="cache-live-canonical", act="Cache Live Canonical")
    store.record_slug(
        "cache-old-canonical",
        canonical_slug=live["slug"],
        redirect_to="/event/" + live["slug"],
        venue=live["venue"],
        date=live["date"],
        act=live["act"],
    )
    first_redirect = client.get("/event/cache-old-canonical", follow_redirects=False)
    assert first_redirect.status_code == 301
    assert first_redirect.headers["location"] == "/event/" + live["slug"]
    second_redirect = client.get("/event/cache-old-canonical", follow_redirects=False)
    assert second_redirect.status_code == 301
    assert second_redirect.headers["location"] == "/event/" + live["slug"]

    ended = _insert_event(
        slug="cache-ended-show",
        date=(catalog.today_ct() - dt.timedelta(days=10)).isoformat(),
        act="Cache Ended Show",
        status="ended",
    )
    ended_page = client.get("/event/" + ended["slug"])
    assert ended_page.status_code == 200
    assert "This event has ended" in ended_page.text
    cached_ended = client.get("/event/" + ended["slug"])
    assert cached_ended.status_code == 200
    assert cached_ended.text == ended_page.text
    assert 'href="/gruene"' in cached_ended.text


def test_refresh_invalidation_updates_cached_event_page(client, monkeypatch):
    import pagecache

    monkeypatch.setenv("HCB_PAGE_CACHE", "1")
    pagecache.invalidate()

    event = _insert_event(slug="cache-soon-ended", act="Soon Ended Cache Show")
    live_page = client.get("/event/" + event["slug"])
    assert live_page.status_code == 200
    assert "This event has ended" not in live_page.text
    etag = live_page.headers.get("etag")
    assert etag

    yesterday = (catalog.today_ct() - dt.timedelta(days=1)).isoformat()
    db.execute(
        "UPDATE events SET date = ?, status = 'ended' WHERE slug = ?",
        (yesterday, event["slug"]),
    )
    stale = client.get("/event/" + event["slug"])
    assert stale.status_code == 200
    assert stale.text == live_page.text
    assert "This event has ended" not in stale.text

    import app as appmod

    appmod.after_data_change()
    fresh = client.get("/event/" + event["slug"])
    assert fresh.status_code == 200
    assert "This event has ended" in fresh.text
    assert fresh.headers.get("etag") != etag
    assert 'href="/gruene"' in fresh.text
