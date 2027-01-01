import datetime as dt
import json
import pathlib

from html import unescape

import catalog
import scraper
import store
import venues

FIX = pathlib.Path(__file__).parent / "fixtures"
TODAY = dt.date(2027, 1, 1)
BARONS = "The Club at Barons CreekSide"
DOBBS = "Salvador DOBBS"


def _barons_html():
    return (FIX / "barons_creekside_club.html").read_text(encoding="utf-8")


def _dobbs_tribe():
    return json.loads((FIX / "dobbs_tribe.json").read_text(encoding="utf-8"))


def test_barons_parser_reads_named_thursday_saturday_lineup():
    rows = scraper.parse_barons_creekside(_barons_html(), today=TODAY)
    by_date = {row["date"]: row for row in rows}
    assert [row["date"] for row in rows] == [
        "2027-01-01", "2027-01-02", "2027-01-07", "2027-01-08", "2027-01-09",
        "2027-01-14", "2027-01-15", "2027-01-16", "2027-01-21", "2027-01-22",
        "2027-01-23", "2027-01-28", "2027-01-29", "2027-01-30",
    ]
    assert by_date["2027-01-01"]["act"] == "Don Crandall"
    assert by_date["2027-01-02"]["act"] in (
        'Doug "The Songman" & Randy',
        "Doug “The Songman” & Randy",
    )
    assert by_date["2027-01-07"]["act"] == "Phil Luna"
    assert by_date["2027-01-08"]["act"] == "Kim Carson"
    assert by_date["2027-01-09"]["act"] == "Keith Heckroth as Brodie Wild"
    assert by_date["2027-01-16"]["act"] == "Annie Lenoir"
    assert by_date["2027-01-22"]["act"] == "Thomas Michael Riley"
    assert by_date["2027-01-22"]["price"] == "$7"
    assert by_date["2027-01-28"]["act"] == "Ben Beckendorf"
    assert by_date["2027-01-29"]["act"] == "ShAnnie"
    assert all(row["venue"] == BARONS and row["area"] == "Fredericksburg" for row in rows)
    assert all(row["category"] == "Music" for row in rows)
    # Two published windows are not tied to dates, so undated lines use 6:30pm.
    assert all(row["time"] == "6:30pm" for row in rows)
    assert "2026-12-31" not in by_date
    assert catalog.town_for(rows[0]) == "Fredericksburg"


def test_barons_parser_keeps_an_unambiguous_line_time():
    html = """
    <html><body>
    <h1>The Club at Barons CreekSide</h1>
    <p>Live music from 6:15 pm – 9:15 pm</p>
    <p>Live music 6:30pm – 9:30 pm</p>
    <p>Fri Jan 1: Don Crandall 7:00 pm</p>
    <p>Sat Jan 2: Doug &amp; Randy</p>
    </body></html>
    """
    rows = scraper.parse_barons_creekside(html, today=TODAY)
    by_date = {row["date"]: row for row in rows}
    assert by_date["2027-01-01"]["time"] == "7pm"
    assert by_date["2027-01-02"]["time"] == "6:30pm"


def test_barons_parser_stops_before_page_chrome_after_last_show():
    html = _barons_html().replace(
        "</table>",
        "</table><h2>Recent Posts</h2><p>Barons CreekSide | 5 Cozy Things to Do</p>",
    )
    rows = scraper.parse_barons_creekside(html, today=TODAY)
    last = next(row for row in rows if row["date"] == "2027-01-30")
    assert last["act"] == "Keith Heckroth as Brodie Wild"


def test_barons_parser_returns_empty_for_unrelated_html():
    assert scraper.parse_barons_creekside("<html><body>No club calendar</body></html>", today=TODAY) == []


def test_barons_fetch_failure_logs_warning_and_returns_empty(capsys):
    def getter(_url, **_kw):
        raise RuntimeError("club page down")

    rows = scraper.scrape_barons_creekside(today=TODAY, getter=getter)
    assert rows == []
    err = capsys.readouterr().err
    assert "warning: The Club at Barons CreekSide fetch failed" in err
    assert "club page down" in err


def test_dobbs_tribe_parser_keeps_music_and_extracts_performers():
    rows = scraper.parse_dobbs_tribe(_dobbs_tribe(), today=TODAY)
    titles = [row["act"] for row in rows]
    assert titles == [
        "Billy Snipes",
        "Hogan & Moss",
        "Brad Blackburn",
        "Hogan & Moss",
        "Sean Slater with Brian Heckler",
        "Hogan & Moss",
        "Bobby Joe and Rock Solid",
        "Hogan & Moss",
        "Matt Parker",
    ]
    assert "Karaoke Night" not in " ".join(titles)
    assert "Trivia Night" not in " ".join(titles)
    assert all(row["venue"] == DOBBS and row["area"] == "Boerne" for row in rows)
    assert rows[0]["date"] == "2027-01-02"
    assert rows[0]["time"] == "9pm"
    assert rows[0]["ticket"].startswith("https://theboernelife.com/events/")
    assert catalog.town_for(rows[0]) == "Boerne"


def test_dobbs_ical_and_jsonld_parsers_use_chicago_times():
    ical_rows = scraper.parse_dobbs_ical((FIX / "dobbs_venue.ics").read_text(encoding="utf-8"), today=TODAY)
    assert [row["act"] for row in ical_rows][:3] == ["Billy Snipes", "Hogan & Moss", "Brad Blackburn"]
    assert ical_rows[0]["time"] == "9pm"
    assert ical_rows[0]["date"] == "2027-01-02"

    venue_rows = scraper.parse_dobbs_jsonld(
        (FIX / "dobbs_venue_jsonld.html").read_text(encoding="utf-8"),
        today=TODAY,
        source=scraper.DOBBS_VENUE_PAGE,
    )
    assert venue_rows[0]["act"] == "Billy Snipes"
    assert venue_rows[0]["time"] == "9pm"
    assert all(row["venue"] == DOBBS for row in venue_rows)

    live_rows = scraper.parse_dobbs_jsonld(
        (FIX / "boernelife_live_music_jsonld.html").read_text(encoding="utf-8"),
        today=TODAY,
    )
    live_acts = [row["act"] for row in live_rows]
    assert "Billy Snipes" in live_acts
    assert "Hogan & Moss" in live_acts
    assert all(row["venue"] == DOBBS for row in live_rows)
    assert "Jeremy Parsons" not in live_acts


def test_dobbs_venue_name_match_is_tolerant():
    assert scraper.is_dobbs_venue_name("Salvador DOBBS")
    assert scraper.is_dobbs_venue_name("Salvador Dobbs")
    assert scraper.is_dobbs_venue_name("Live music at DOBBS")
    assert not scraper.is_dobbs_venue_name("The Bevy Hotel")


def test_dobbs_dedupes_existing_venue_date_performer():
    rows = scraper.parse_dobbs_tribe(_dobbs_tribe(), today=TODAY)
    existing = [{
        "date": "2027-01-02",
        "venue": DOBBS,
        "act": "Live Music with Billy Snipes at Salvador DOBBS",
        "area": "Boerne",
        "category": "Music",
        "time": "9pm",
        "ticket": "",
        "source": "",
        "price": "",
    }]
    kept = scraper.dedupe_dobbs_rows(rows, existing=existing)
    assert all(row["act"] != "Billy Snipes" for row in kept)
    assert any(row["act"] == "Brad Blackburn" for row in kept)

    merged = scraper.dedupe_dobbs_events(existing + rows)
    billy = [row for row in merged if row["date"] == "2027-01-02"]
    assert len(billy) == 1
    assert billy[0]["act"] in ("Billy Snipes", "Live Music with Billy Snipes at Salvador DOBBS")


def test_dobbs_scraper_uses_tribe_fixture_without_network():
    payload = _dobbs_tribe()
    fetched = []

    class FakeResponse:
        def __init__(self, payload=None, text=""):
            self._payload = payload
            self.text = text

        def json(self):
            return self._payload

    def getter(url, **_kw):
        fetched.append(url)
        if "wp-json/tribe/events/v1/events" in url:
            return FakeResponse(payload=payload)
        raise AssertionError("unexpected fallback fetch: %s" % url)

    rows = scraper.scrape_dobbs(today=TODAY, getter=getter)
    assert fetched and "search=Salvador" in fetched[0]
    assert len(rows) == 9
    assert rows[0]["act"] == "Billy Snipes"


def test_dobbs_fetch_failure_logs_warning_and_returns_empty(capsys):
    def getter(_url, **_kw):
        raise RuntimeError("boerne life down")

    rows = scraper.scrape_dobbs(today=TODAY, getter=getter)
    assert rows == []
    err = capsys.readouterr().err
    assert "warning:" in err
    assert "Salvador DOBBS" in err
    assert "fetch failed" in err


def test_new_venues_are_registered_without_seo_pages(client):
    assert BARONS in scraper.TRACKED_VENUES
    assert DOBBS in scraper.TRACKED_VENUES
    assert BARONS not in venues.FIRST_WAVE
    assert DOBBS not in venues.FIRST_WAVE
    barons = store.venue_record(BARONS)
    dobbs = store.venue_record(DOBBS)
    assert barons["address"] == "316 Goehmann Ln, Fredericksburg, TX 78624"
    assert dobbs["address"] == "512 River Rd, Boerne, TX 78006"
    html = unescape(client.get("/venues").text)
    assert BARONS in html
    assert DOBBS in html
    assert "316 Goehmann Ln, Fredericksburg, TX 78624" in html
    assert "512 River Rd, Boerne, TX 78006" in html
    assert client.get("/venues/the-club-at-barons-creekside").status_code == 404
    assert client.get("/venues/salvador-dobbs").status_code == 404


def test_new_scrapers_fail_soft_without_crashing_refresh():
    prev = {
        BARONS: [{
            "date": "2027-01-02", "venue": BARONS, "act": "Cached Club Show",
            "area": "Fredericksburg", "category": "Music", "time": "6:30pm",
            "ticket": "", "source": "", "price": "Free",
        }],
        DOBBS: [],
    }
    rows, health = scraper.run_job(
        [BARONS],
        lambda: scraper.scrape_barons_creekside(
            today=TODAY, getter=lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("403")),
        ),
        prev,
        {},
        "2027-01-01",
        "2027-02-20",
        "2027-01-01T07:00:00-06:00",
    )
    # Fetch failure returns [] so the refresh continues; cached fallback is unused.
    assert rows == []
    assert health[BARONS]["status"] == "ok"

    empty, empty_health = scraper.run_job(
        [DOBBS],
        lambda: scraper.scrape_dobbs(
            today=TODAY, getter=lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("403")),
        ),
        prev,
        {},
        "2027-01-01",
        "2027-02-20",
        "2027-01-01T07:00:00-06:00",
    )
    assert empty == []
    assert empty_health[DOBBS]["status"] == "ok"
