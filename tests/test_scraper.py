import datetime as dt

import catalog
import scraper


ICAL = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
DTSTART;TZID=America/Chicago:20261227T113000
SUMMARY:Mel Garsek
URL:https://gruenehall.com/event/mel-garsek-3/
LOCATION:Gruene Hall
CATEGORIES:Free Event
END:VEVENT
BEGIN:VEVENT
DTSTART;TZID=America/Chicago:20261229T180000
SUMMARY:Swing Dance Lessons
LOCATION:Gruene Hall
CATEGORIES:Free Event
END:VEVENT
END:VCALENDAR
"""


def test_parse_ical_and_window():
    rows = scraper.parse_ical(ICAL)
    assert len(rows) == 2
    assert rows[0]["summary"] == "Mel Garsek"
    cfg = next(c for c in scraper.ICAL_VENUES if c["venue"] == "Gruene Hall")
    kept = scraper.scrape_ical_venue(cfg, text=ICAL)
    titles = [r["act"] for r in kept]
    assert "Mel Garsek" in titles
    assert "Swing Dance Lessons" not in titles
    lo, hi = "2026-12-27", "2027-02-15"
    assert scraper.in_window(kept[0], lo, hi)
    assert not scraper.in_window({"date": "2026-12-26"}, lo, hi)


def test_tribe_rest_parser():
    cfg = next(c for c in scraper.ICAL_VENUES if c["venue"] == "Krause's Cafe")
    payload = {
        "events": [
            {
                "title": "Hannah Swann",
                "start_date": "2026-12-27 11:00:00",
                "all_day": False,
                "url": "https://krausescafe.com/event/hannah-swann-2/",
                "cost": "",
                "categories": [{"name": "Live Music"}],
                "venue": {"venue": "Krause's"},
            }
        ]
    }
    rows = scraper.parse_tribe_rest(payload, cfg, today=dt.date(2026, 12, 27))
    assert len(rows) == 1
    assert rows[0]["act"] == "Hannah Swann"
    assert rows[0]["price"] == "Free"
    assert rows[0]["time"] == "11am"


def test_market_days_second_weekend():
    sat = scraper.second_saturday(2027, 2)
    assert sat == dt.date(2027, 2, 13)
    rows = scraper.parse_market_days(today=dt.date(2026, 12, 27))
    assert rows
    assert all(r["venue"] == "Boerne Market Days" for r in rows)


def test_challenge_detection_and_fallback_window():
    assert scraper.looks_like_challenge(403, "Just a moment...")
    assert scraper.looks_like_challenge(202, "<html>/.well-known/sgcaptcha/")
    assert not scraper.looks_like_challenge(200, "BEGIN:VCALENDAR")
    prev = {"Gruene Hall": [{"date": "2026-12-27", "venue": "Gruene Hall", "act": "Cached", "area": "Gruene", "category": "Music", "time": "", "ticket": "", "source": "", "price": "Free"}]}
    rows, health = scraper.run_job(
        ["Gruene Hall"],
        lambda: (_ for _ in ()).throw(RuntimeError("403")),
        prev,
        {"Gruene Hall": {"last_ok": None}},
        "2026-12-27",
        "2027-02-15",
        "2026-12-27T07:00:00-06:00",
    )
    assert health["Gruene Hall"]["status"] == "fallback"
    assert rows[0]["act"] == "Cached"


def test_filter_helpers_tonight_and_search():
    today = dt.date(2026, 12, 27)
    events = [
        {"date": "2026-12-27", "act": "Mel Garsek", "venue": "Gruene Hall", "area": "Gruene", "group": "Gruene / New Braunfels", "category": "Music", "price": "Free"},
        {"date": "2026-12-26", "act": "Yesterday", "venue": "Gruene Hall", "area": "Gruene", "group": "Gruene / New Braunfels", "category": "Music", "price": "Free"},
        {"date": "2026-12-28", "act": "Farmers Market", "venue": "The Pearl", "area": "San Antonio – Pearl", "group": "North SA", "category": "Festival/Market", "price": ""},
    ]
    tonight = catalog.filter_events(events, when="tonight", today=today)
    assert [e["act"] for e in tonight] == ["Mel Garsek"]
    search = catalog.filter_events(events, q="pearl", today=today)
    assert [e["act"] for e in search] == ["Farmers Market"]
    weekend = catalog.weekend_bounds(today)
    assert weekend == (today, today)


def test_weekend_spotlight_prefers_featured_then_fills_three():
    today = dt.date(2026, 12, 27)
    featured = [{
        "slug": "featured-one", "date": "2026-12-27", "act": "Pat Green", "venue": "Gruene Hall",
        "area": "Gruene", "group": "Gruene / New Braunfels", "category": "Music", "featured": True,
        "ticket": "https://example.com/pat",
    }]
    upcoming = featured + [
        {"slug": "a", "date": "2026-12-27", "act": "Mel Garsek", "venue": "Gruene Hall", "area": "Gruene",
         "group": "Gruene / New Braunfels", "category": "Music", "ticket": "https://example.com/mel"},
        {"slug": "b", "date": "2026-12-27", "act": "Farmers Market", "venue": "The Pearl", "area": "San Antonio – Pearl",
         "group": "North SA", "category": "Festival/Market", "ticket": ""},
        {"slug": "c", "date": "2026-12-27", "act": "Live Music with Steve Garry Duo at Singing Water Vineyards",
         "venue": "Singing Water Vineyards", "area": "Comfort", "group": "Comfort", "category": "Music", "ticket": ""},
        {"slug": "d", "date": "2026-12-28", "act": "Bob Schneider & Band", "venue": "The Pearl", "area": "San Antonio – Pearl",
         "group": "North SA", "category": "Music", "ticket": "https://example.com/bob"},
    ]
    picks = catalog.weekend_spotlight(upcoming, featured, today=today, limit=3)
    assert len(picks) == 3
    assert picks[0]["slug"] == "featured-one"
    slugs = [e["slug"] for e in picks]
    assert len(set(slugs)) == 3
    record = catalog.public_event_record(upcoming[1], "https://hillcountrybeat.com")
    assert record["title"] == "Mel Garsek"
    assert record["city"] == "Gruene"
    assert record["url"] == "https://hillcountrybeat.com/event/a"
    assert record["event_url"] == "https://example.com/mel"
