import datetime as dt
import json
import pathlib

import catalog
import scraper

FIX = pathlib.Path(__file__).parent / "fixtures"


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


def test_gruene_tribe_parser_keeps_free_and_ticketed_shows():
    cfg = next(c for c in scraper.ICAL_VENUES if c["venue"] == "Gruene Hall")
    payload = json.loads((FIX / "gruene_tribe.json").read_text(encoding="utf-8"))
    rows = scraper.parse_tribe_rest(payload, cfg, today=dt.date(2026, 12, 27))
    titles = [r["act"] for r in rows]
    assert titles == [
        "Mel Garsek",
        "Lance Roark with special guest Ellis Bullard",
        "Two Ton Tuesday Holiday Show",
        "Hair of the Dog Day",
    ]
    assert "Swing Dance Lessons" not in titles
    by_act = {r["act"]: r for r in rows}
    assert by_act["Mel Garsek"]["price"] == "Free"
    assert by_act["Mel Garsek"]["time"] == "11:30am"
    assert by_act["Lance Roark with special guest Ellis Bullard"]["price"] == "$15"
    assert by_act["Lance Roark with special guest Ellis Bullard"]["ticket"].startswith(
        "https://www.prekindle.com/event/64192-lance-roark-new-braunfels"
    )
    assert by_act["Two Ton Tuesday Holiday Show"]["price"] == "$15"
    assert all(r["venue"] == "Gruene Hall" for r in rows)
    assert all(r["source"] == "https://gruenehall.com/events/" for r in rows)


def test_gruene_prekindle_parser_reads_ticketed_calendar():
    html = (FIX / "gruene_prekindle.html").read_text(encoding="utf-8")
    rows = scraper.parse_gruene_prekindle(html)
    assert [r["act"] for r in rows] == [
        "Lance Roark with special guest Ellis Bullard",
        "Cody Canada & The Departed",
        "New Year's Eve with Pat Green (Early Show)",
        "Drive-By Truckers",
    ]
    assert rows[0]["date"] == "2026-12-27"
    assert rows[0]["time"] == "Doors 7:00pm, Start 8:00pm"
    assert rows[0]["ticket"].startswith("https://www.prekindle.com/event/64192-lance-roark")
    assert rows[0]["price"] == "$15"
    assert rows[0]["source"] == scraper.GRUENE_PREKINDLE_URL
    assert rows[2]["time"] == "Doors 5:00pm, Start 6:00pm"


def test_gruene_falls_back_to_prekindle_when_official_site_is_blocked(monkeypatch):
    html = (FIX / "gruene_prekindle.html").read_text(encoding="utf-8")

    def blocked(*_a, **_k):
        raise RuntimeError("blocked by bot challenge (403) for https://gruenehall.com/events/")

    monkeypatch.setattr(scraper, "scrape_gruene_tribe", blocked)
    monkeypatch.setattr(scraper, "scrape_gruene_ical", blocked)
    monkeypatch.setattr(scraper, "scrape_gruene_html", blocked)
    monkeypatch.setattr(scraper, "fetch_text", lambda url, **kw: html)

    rows = scraper.scrape_gruene_hall()
    assert scraper.scrape_gruene_hall.last_source == "prekindle"
    assert rows[0]["act"] == "Lance Roark with special guest Ellis Bullard"
    assert rows[0]["venue"] == "Gruene Hall"
    lo, hi = "2026-12-27", "2027-02-15"
    kept = [r for r in rows if scraper.in_window(r, lo, hi)]
    assert [r["act"] for r in kept] == [
        "Lance Roark with special guest Ellis Bullard",
        "Cody Canada & The Departed",
        "New Year's Eve with Pat Green (Early Show)",
    ]
    assert "Drive-By Truckers" not in [r["act"] for r in kept]


def test_gruene_raises_when_every_live_source_fails(monkeypatch):
    def blocked(*_a, **_k):
        raise RuntimeError("blocked by bot challenge (403)")

    monkeypatch.setattr(scraper, "scrape_gruene_tribe", blocked)
    monkeypatch.setattr(scraper, "scrape_gruene_ical", blocked)
    monkeypatch.setattr(scraper, "scrape_gruene_html", blocked)
    monkeypatch.setattr(scraper, "scrape_gruene_prekindle", blocked)
    try:
        scraper.scrape_gruene_hall()
        assert False, "expected Gruene Hall live sources to fail"
    except RuntimeError as e:
        assert "live sources failed" in str(e)

    prev = {
        "Gruene Hall": [{
            "date": "2026-12-28", "venue": "Gruene Hall", "act": "Cached Show",
            "area": "Gruene", "category": "Music", "time": "6pm",
            "ticket": "", "source": "", "price": "Free",
        }]
    }
    rows, health = scraper.run_job(
        ["Gruene Hall"],
        scraper.scrape_gruene_hall,
        prev,
        {"Gruene Hall": {"last_ok": "2026-12-20T06:00:00-06:00"}},
        "2026-12-27",
        "2027-02-15",
        "2026-12-27T07:00:00-06:00",
    )
    assert health["Gruene Hall"]["status"] == "fallback"
    assert rows[0]["act"] == "Cached Show"


def test_bevy_timely_parser_keeps_music_and_applies_filters():
    cfg = next(c for c in scraper.ICAL_VENUES if c["venue"] == "The Bevy Hotel")
    payload = json.loads((FIX / "bevy_timely.json").read_text(encoding="utf-8"))
    rows = scraper.parse_timely_bevy(payload, cfg, today=dt.date(2026, 12, 29))
    titles = [r["act"] for r in rows]
    assert titles == [
        "Live Music at The Bevy Hotel",
        "Live Music at The Bevy Hotel",
        "Holiday Brunch at The Bevy Hotel",
    ]
    assert "Trivia Night at The Bevy Hotel" not in titles
    assert "Chamber Luncheon at The Bevy Hotel" not in titles
    assert "Live Music at Valeria" not in titles
    assert rows[0]["date"] == "2027-01-02"
    assert rows[0]["time"] == "7pm"
    assert rows[0]["price"] == "Free"
    assert rows[0]["venue"] == "The Bevy Hotel"
    assert rows[0]["category"] == "Music"
    assert rows[0]["ticket"].startswith(
        "https://events.timely.fun/e6hnx1k2/event/live-music-at-the-bevy-hotel-2"
    )
    assert rows[0]["source"] == scraper.VISIT_BOERNE_CALENDAR
    assert rows[1]["date"] == "2027-01-08"
    assert rows[2]["category"] == "Festival/Market"
    assert all(r["date"] >= "2026-12-29" for r in rows)


def test_bevy_timely_scraper_pages_without_network():
    payload = json.loads((FIX / "bevy_timely.json").read_text(encoding="utf-8"))
    fetched = []

    class FakeResponse:
        def json(self_inner):
            return payload

    def getter(url):
        fetched.append(url)
        return FakeResponse()

    rows = scraper.scrape_bevy_timely(today=dt.date(2026, 12, 29), getter=getter)
    assert len(fetched) == 1
    assert "calendars/54730033/events" in fetched[0]
    assert "start_date=2026-12-29" in fetched[0]
    assert [r["date"] for r in rows] == ["2027-01-02", "2027-01-08", "2027-01-10"]


def test_bevy_falls_back_to_boernelife_when_timely_fails(monkeypatch):
    fallback = [{
        "date": "2027-01-03",
        "venue": "The Bevy Hotel",
        "area": "Boerne",
        "category": "Music",
        "act": "Live Music at The Bevy Hotel",
        "time": "7pm",
        "ticket": "https://theboernelife.com/venue/the-bevy-hotel-boerne/",
        "source": "https://theboernelife.com/venue/the-bevy-hotel-boerne/",
        "price": "Free",
    }]

    def timely_down(*_a, **_k):
        raise RuntimeError("Visit Boerne Timely unavailable")

    monkeypatch.setattr(scraper, "scrape_bevy_timely", timely_down)
    monkeypatch.setattr(scraper, "scrape_ical_venue", lambda cfg: fallback)
    rows = scraper.scrape_bevy()
    assert scraper.scrape_bevy.last_source == "boernelife"
    assert rows[0]["act"] == "Live Music at The Bevy Hotel"


def test_bevy_raises_when_every_live_source_fails(monkeypatch):
    def blocked(*_a, **_k):
        raise RuntimeError("source unavailable")

    monkeypatch.setattr(scraper, "scrape_bevy_timely", blocked)
    monkeypatch.setattr(scraper, "scrape_ical_venue", blocked)
    try:
        scraper.scrape_bevy()
        assert False, "expected Bevy live sources to fail"
    except RuntimeError as e:
        assert "live sources failed" in str(e)

    prev = {
        "The Bevy Hotel": [{
            "date": "2027-01-02", "venue": "The Bevy Hotel", "act": "Cached Bevy Show",
            "area": "Boerne", "category": "Music", "time": "7pm",
            "ticket": "", "source": "", "price": "Free",
        }]
    }
    rows, health = scraper.run_job(
        ["The Bevy Hotel"],
        scraper.scrape_bevy,
        prev,
        {"The Bevy Hotel": {"last_ok": "2026-12-20T06:00:00-06:00"}},
        "2026-12-29",
        "2027-02-17",
        "2026-12-29T07:00:00-06:00",
    )
    assert health["The Bevy Hotel"]["status"] == "fallback"
    assert rows[0]["act"] == "Cached Bevy Show"


def test_duck_timely_parser_keeps_listed_dates_and_applies_filters():
    cfg = next(c for c in scraper.ICAL_VENUES if c["venue"] == "The Dodging Duck Brewhaus")
    payload = json.loads((FIX / "duck_timely.json").read_text(encoding="utf-8"))
    rows = scraper.parse_timely_duck(payload, cfg, today=dt.date(2026, 12, 29))
    titles = [r["act"] for r in rows]
    assert titles == [
        "Live at The Duck",
        "Weekend Lunch Tunes at The Duck",
        "Live at The Duck",
        "Live at The Duck",
        "Pat Green",
        "Patio Session",
    ]
    assert "Trivia Night at The Dodging Duck Brewhaus" not in titles
    assert "Live Music at The Bevy Hotel" not in titles
    assert rows[0]["date"] == "2026-12-31"
    assert rows[0]["time"] == "5:30pm"
    assert rows[0]["price"] == "Free"
    assert rows[0]["venue"] == "The Dodging Duck Brewhaus"
    assert rows[0]["area"] == "Boerne"
    assert rows[0]["category"] == "Music"
    assert rows[0]["ticket"].startswith(
        "https://events.timely.fun/e6hnx1k2/event/live-at-the-duck-2"
    )
    assert rows[0]["source"] == scraper.VISIT_BOERNE_CALENDAR
    assert rows[1]["date"] == "2027-01-02"
    assert rows[1]["time"] == "11am"
    assert rows[1]["act"] == "Weekend Lunch Tunes at The Duck"
    assert rows[4]["act"] == "Pat Green"
    assert rows[5]["price"] == "Free"
    assert all(r["date"] >= "2026-12-29" for r in rows)
    assert "2026-12-26" not in [r["date"] for r in rows]


def test_duck_timely_scraper_pages_and_dedupes_without_network():
    payload = json.loads((FIX / "duck_timely.json").read_text(encoding="utf-8"))
    fetched = []

    class FakeResponse:
        def json(self_inner):
            return payload

    def getter(url):
        fetched.append(url)
        return FakeResponse()

    rows = scraper.scrape_duck_timely(today=dt.date(2026, 12, 29), getter=getter)
    assert len(fetched) == 1
    assert "calendars/54730033/events" in fetched[0]
    assert "start_date=2026-12-29" in fetched[0]
    assert [(r["date"], r["time"], r["act"]) for r in rows] == [
        ("2026-12-31", "5:30pm", "Live at The Duck"),
        ("2027-01-02", "11am", "Weekend Lunch Tunes at The Duck"),
        ("2027-01-02", "5:30pm", "Live at The Duck"),
        ("2027-01-09", "6pm", "Pat Green"),
        ("2027-01-10", "5:30pm", "Patio Session"),
    ]


def test_duck_boernelife_html_fallback_parses_fixture():
    cfg = next(c for c in scraper.ICAL_VENUES if c["venue"] == "The Dodging Duck Brewhaus")
    html = (FIX / "duck_boernelife.html").read_text(encoding="utf-8")
    rows = scraper.parse_boernelife_jsonld(html, cfg)
    titles = [r["act"] for r in rows]
    assert titles == [
        "Live Music at The Dodging Duck Brewhaus",
        "Weekend Lunch Tunes at The Dodging Duck Brewhaus",
    ]
    assert "Trivia Night at The Dodging Duck Brewhaus" not in titles
    assert rows[0]["date"] == "2026-12-31"
    assert rows[0]["time"] == "5:30pm"
    assert rows[0]["venue"] == "The Dodging Duck Brewhaus"
    priced = scraper._apply_default_price(rows, cfg)
    assert all(r["price"] == "Free" for r in priced)


def test_duck_falls_back_to_boernelife_when_timely_fails(monkeypatch):
    fallback = [{
        "date": "2026-12-31",
        "venue": "The Dodging Duck Brewhaus",
        "area": "Boerne",
        "category": "Music",
        "act": "Live Music at The Dodging Duck Brewhaus",
        "time": "5:30pm",
        "ticket": "https://theboernelife.com/venue/the-dodging-duck-brewhaus/",
        "source": "https://theboernelife.com/venue/the-dodging-duck-brewhaus/",
        "price": "",
    }]

    def timely_down(*_a, **_k):
        raise RuntimeError("Visit Boerne Timely unavailable")

    monkeypatch.setattr(scraper, "scrape_duck_timely", timely_down)
    monkeypatch.setattr(scraper, "scrape_ical_venue", lambda cfg: fallback)
    rows = scraper.scrape_duck()
    assert scraper.scrape_duck.last_source == "boernelife"
    assert rows[0]["act"] == "Live Music at The Dodging Duck Brewhaus"
    assert rows[0]["price"] == "Free"


def test_duck_raises_when_every_live_source_fails(monkeypatch):
    def blocked(*_a, **_k):
        raise RuntimeError("source unavailable")

    monkeypatch.setattr(scraper, "scrape_duck_timely", blocked)
    monkeypatch.setattr(scraper, "scrape_ical_venue", blocked)
    try:
        scraper.scrape_duck()
        assert False, "expected Duck live sources to fail"
    except RuntimeError as e:
        assert "live sources failed" in str(e)

    prev = {
        "The Dodging Duck Brewhaus": [{
            "date": "2026-12-31", "venue": "The Dodging Duck Brewhaus",
            "act": "Cached Duck Show", "area": "Boerne", "category": "Music",
            "time": "5:30pm", "ticket": "", "source": "", "price": "Free",
        }]
    }
    rows, health = scraper.run_job(
        ["The Dodging Duck Brewhaus"],
        scraper.scrape_duck,
        prev,
        {"The Dodging Duck Brewhaus": {"last_ok": "2026-12-20T06:00:00-06:00"}},
        "2026-12-29",
        "2027-02-17",
        "2026-12-29T07:00:00-06:00",
    )
    assert health["The Dodging Duck Brewhaus"]["status"] == "fallback"
    assert rows[0]["act"] == "Cached Duck Show"


def test_shared_timely_parser_keeps_bevy_behavior_on_duck_fixture():
    bevy_cfg = next(c for c in scraper.ICAL_VENUES if c["venue"] == "The Bevy Hotel")
    duck_payload = json.loads((FIX / "duck_timely.json").read_text(encoding="utf-8"))
    bevy_rows = scraper.parse_timely_bevy(duck_payload, bevy_cfg, today=dt.date(2026, 12, 29))
    assert [r["act"] for r in bevy_rows] == ["Live Music at The Bevy Hotel"]
    bevy_payload = json.loads((FIX / "bevy_timely.json").read_text(encoding="utf-8"))
    duck_rows = scraper.parse_timely_duck(bevy_payload, today=dt.date(2026, 12, 29))
    assert duck_rows == []

