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


def test_barons_parser_keeps_colon_clock_times_in_the_act_line():
    html = """
    <html><body>
    <h1>The Club at Barons CreekSide</h1>
    <p>Fri Jan 1: Don Crandall 7:00 pm</p>
    </body></html>
    """
    rows = scraper.parse_barons_creekside(html, today=TODAY)
    assert rows[0]["act"] == "Don Crandall"
    assert rows[0]["time"] == "7pm"


def test_barons_parser_reads_noon_start_for_twelve_to_two():
    html = """
    <html><body>
    <h1>The Club at Barons CreekSide</h1>
    <p>Fri Jan 1: Midday Set 12–2pm</p>
    </body></html>
    """
    rows = scraper.parse_barons_creekside(html, today=TODAY)
    assert rows[0]["act"] == "Midday Set"
    assert rows[0]["time"] == "12pm"
    assert catalog.parse_event_time("12–2pm") == (12, 0)


def test_barons_parser_reads_morning_start_when_range_crosses_noon():
    html = """
    <html><body>
    <h1>The Club at Barons CreekSide</h1>
    <p>Fri Jan 1: Brunch Set 11 - 2pm</p>
    </body></html>
    """
    rows = scraper.parse_barons_creekside(html, today=TODAY)
    assert rows[0]["act"] == "Brunch Set"
    assert rows[0]["time"] == "11am"


def test_barons_parser_reads_start_of_time_range_and_strips_it():
    html = """
    <html><body>
    <h1>The Club at Barons CreekSide</h1>
    <p>Fri Jan 1: Don Crandall 7-10 pm</p>
    </body></html>
    """
    rows = scraper.parse_barons_creekside(html, today=TODAY)
    assert len(rows) == 1
    assert rows[0]["act"] == "Don Crandall"
    assert rows[0]["time"] == "7pm"


def test_barons_stale_dates_roll_only_when_weekday_matches():
    html = """
    <html><body>
    <h1>The Club at Barons CreekSide</h1>
    <p>Fri Jan 1: Don Crandall</p>
    <p>Sat Jan 2: Doug &amp; Randy</p>
    </body></html>
    """
    kept = scraper.parse_barons_creekside(html, today=dt.date(2027, 2, 15))
    assert kept == []
    rolled = scraper.parse_barons_creekside(
        """
        <html><body>
        <h1>The Club at Barons CreekSide</h1>
        <p>Sat Jan 1: New Year Set</p>
        </body></html>
        """,
        today=dt.date(2027, 2, 15),
    )
    assert [row["date"] for row in rolled] == ["2028-01-01"]
    assert rolled[0]["act"] == "New Year Set"


def test_barons_fetch_failure_raises_for_fallback():
    def getter(_url, **_kw):
        raise RuntimeError("club page down")

    try:
        scraper.scrape_barons_creekside(today=TODAY, getter=getter)
        assert False, "expected Barons fetch failure to raise"
    except RuntimeError as e:
        assert "club page down" in str(e)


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
        venue_scoped=True,
    )
    venue_acts = [row["act"] for row in venue_rows]
    assert venue_rows[0]["act"] == "Billy Snipes"
    assert venue_rows[0]["time"] == "9pm"
    assert "Sean Slater with Brian Heckler" in venue_acts
    assert "Bobby Joe and Rock Solid" in venue_acts
    assert "Matt Parker" in venue_acts
    assert len(venue_rows) == 9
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
    assert scraper.is_dobbs_venue_name("DOBBS")
    assert not scraper.is_dobbs_venue_name("The Bevy Hotel")


def test_dobbs_title_mention_does_not_override_listed_venue():
    payload = {
        "events": [{
            "title": "Dobbs Tribute Night at The Bevy Hotel",
            "start_date": "2027-01-03 19:00:00",
            "all_day": False,
            "url": "https://theboernelife.com/events/dobbs-tribute/",
            "cost": "",
            "categories": [{"name": "Music"}],
            "venue": {"id": 99, "venue": "The Bevy Hotel"},
        }]
    }
    assert scraper.parse_dobbs_tribe(payload, today=TODAY) == []
    html = """
    <script type="application/ld+json">
    {"@type":"Event","name":"Dobbs Tribute Night at The Bevy Hotel",
     "startDate":"2027-01-03T19:00:00-06:00",
     "location":{"@type":"Place","name":"The Bevy Hotel"}}
    </script>
    """
    assert scraper.parse_dobbs_jsonld(html, today=TODAY) == []


def test_dobbs_filter_skips_food_nights_from_venue_sources():
    payload = {
        "events": [
            {
                "title": "Pizza Night at Salvador DOBBS",
                "start_date": "2027-01-06 18:00:00",
                "all_day": False,
                "url": "https://theboernelife.com/events/pizza-night/",
                "categories": [{"name": "Food"}],
                "venue": {"id": 2257, "venue": "Salvador DOBBS"},
            },
            {
                "title": "Wings Wednesday at Salvador DOBBS",
                "start_date": "2027-01-07 18:00:00",
                "all_day": False,
                "url": "https://theboernelife.com/events/wings-wednesday/",
                "categories": [{"name": "Food"}],
                "venue": {"id": 2257, "venue": "Salvador DOBBS"},
            },
            {
                "title": "Live Music with Billy Snipes at Salvador DOBBS",
                "start_date": "2027-01-02 21:00:00",
                "all_day": False,
                "url": "https://theboernelife.com/events/live-music-with-billy-snipes-at-salvador-dobbs/",
                "categories": [{"name": "Music"}],
                "venue": {"id": 2257, "venue": "Salvador DOBBS"},
            },
        ]
    }
    rows = scraper.parse_dobbs_tribe(payload, today=TODAY)
    assert [row["act"] for row in rows] == ["Billy Snipes"]


def test_dobbs_wing_filter_keeps_artist_names_and_drops_food_nights():
    assert not scraper._dobbs_is_filler("Wings of Fire")
    assert scraper._dobbs_is_filler("Wings Wednesday")
    assert scraper._dobbs_is_filler("Wing Night")
    assert scraper._dobbs_is_filler("Boneless Wings")
    assert scraper._dobbs_is_filler("$1 Wings")
    assert scraper._dobbs_is_filler("$5 burgers")
    assert scraper._dobbs_is_filler("2 for 1")
    assert not scraper._dobbs_is_filler("Wings of Fire")
    payload = {
        "events": [
            {
                "title": "Wings of Fire at Salvador DOBBS",
                "start_date": "2027-01-08 20:00:00",
                "all_day": False,
                "url": "https://theboernelife.com/events/wings-of-fire/",
                "categories": [{"name": "Music"}],
                "venue": {"id": 2257, "venue": "Salvador DOBBS"},
            },
            {
                "title": "Wings Wednesday at Salvador DOBBS",
                "start_date": "2027-01-07 18:00:00",
                "all_day": False,
                "url": "https://theboernelife.com/events/wings-wednesday/",
                "categories": [{"name": "Food"}],
                "venue": {"id": 2257, "venue": "Salvador DOBBS"},
            },
        ]
    }
    rows = scraper.parse_dobbs_tribe(payload, today=TODAY)
    assert [row["act"] for row in rows] == ["Wings of Fire"]


def test_barons_parser_reads_evening_start_when_range_crosses_midnight():
    html = """
    <html><body>
    <h1>The Club at Barons CreekSide</h1>
    <p>Fri Jan 1: Late Set 9 - 1am</p>
    </body></html>
    """
    rows = scraper.parse_barons_creekside(html, today=TODAY)
    assert rows[0]["act"] == "Late Set"
    assert rows[0]["time"] == "9pm"


def test_dobbs_filter_skips_watch_parties_and_food_specials():
    payload = {
        "events": [
            {
                "title": "Cowboys Watch Party at Salvador DOBBS",
                "start_date": "2027-01-04 19:00:00",
                "all_day": False,
                "url": "https://theboernelife.com/events/cowboys-watch-party/",
                "categories": [{"name": "Music"}],
                "venue": {"id": 2257, "venue": "Salvador DOBBS"},
            },
            {
                "title": "Taco Tuesday at Salvador DOBBS",
                "start_date": "2027-01-05 17:00:00",
                "all_day": False,
                "url": "https://theboernelife.com/events/taco-tuesday/",
                "categories": [{"name": "Food"}],
                "venue": {"id": 2257, "venue": "Salvador DOBBS"},
            },
            {
                "title": "Live Music with Billy Snipes at Salvador DOBBS",
                "start_date": "2027-01-02 21:00:00",
                "all_day": False,
                "url": "https://theboernelife.com/events/live-music-with-billy-snipes-at-salvador-dobbs/",
                "categories": [{"name": "Music"}],
                "venue": {"id": 2257, "venue": "Salvador DOBBS"},
            },
        ]
    }
    rows = scraper.parse_dobbs_tribe(payload, today=TODAY)
    assert [row["act"] for row in rows] == ["Billy Snipes"]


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
        def __init__(self, payload=None, text="", url=""):
            self._payload = payload
            self.text = text
            self.url = url

        def json(self):
            return self._payload

    def getter(url, **_kw):
        fetched.append(url)
        if "wp-json/tribe/events/v1/events" in url:
            return FakeResponse(payload=payload, url=url)
        if "ical=1" in url:
            return FakeResponse(text=(FIX / "dobbs_venue.ics").read_text(encoding="utf-8"), url=url)
        if "venue/salvador-dobbs" in url:
            return FakeResponse(text=(FIX / "dobbs_venue_jsonld.html").read_text(encoding="utf-8"), url=url)
        if "live-music-boerne" in url:
            return FakeResponse(text=(FIX / "boernelife_live_music_jsonld.html").read_text(encoding="utf-8"), url=url)
        raise AssertionError("unexpected fetch: %s" % url)

    rows = scraper.scrape_dobbs(today=TODAY, getter=getter)
    assert any("events/?" in url and "venue=2257" in url for url in fetched)
    assert all("live-music-boerne" not in url for url in fetched)
    assert len(rows) == 9
    assert rows[0]["act"] == "Billy Snipes"


def test_dobbs_redirect_that_drops_query_is_not_accepted():
    unrelated = {
        "events": [{
            "title": "Burger Night at Black Board Bar B Q",
            "start_date": "2027-01-02 17:00:00",
            "venue": {"id": 2343, "venue": "Black Board Bar B Q"},
            "categories": [],
        }],
        "total": 1221,
    }
    venue_payload = _dobbs_tribe()

    class FakeResponse:
        def __init__(self, payload=None, text="", url=""):
            self._payload = payload
            self.text = text
            self.url = url

        def json(self):
            return self._payload

    def getter(url, **_kw):
        if "wp-json/tribe/events/v1/events" in url and "venue=2257" in url:
            # Simulate a 301 that drops the query and returns the unfiltered feed.
            return FakeResponse(
                payload=unrelated,
                url="https://theboernelife.com/wp-json/tribe/events/v1/events",
            )
        if "ical=1" in url:
            return FakeResponse(text="<html>not a calendar</html>", url=url.split("?")[0])
        if "venue/salvador-dobbs" in url:
            return FakeResponse(
                text=(FIX / "dobbs_venue_jsonld.html").read_text(encoding="utf-8"),
                url=url,
            )
        if "live-music-boerne" in url:
            return FakeResponse(
                text=(FIX / "boernelife_live_music_jsonld.html").read_text(encoding="utf-8"),
                url=url,
            )
        raise AssertionError(url)

    rows = scraper.scrape_dobbs(today=TODAY, getter=getter)
    titles = [row["act"] for row in rows]
    assert "Burger Night at Black Board Bar B Q" not in titles
    assert "Billy Snipes" in titles
    assert "Sean Slater with Brian Heckler" in titles
    assert "Bobby Joe and Rock Solid" in titles
    assert "Matt Parker" in titles
    assert len(rows) == 9

    def tribe_only(url, **_kw):
        if "wp-json/tribe/events/v1/events" in url:
            return FakeResponse(
                payload=unrelated,
                url="https://theboernelife.com/wp-json/tribe/events/v1/events",
            )
        raise RuntimeError("other sources down")

    try:
        scraper.scrape_dobbs(today=TODAY, getter=tribe_only)
        assert False, "dropped-query Tribe payload must not count as valid data"
    except RuntimeError as e:
        assert "venue sources failed" in str(e) or "dropped venue query" in str(e)

    # A correctly filtered trailing-slash response is accepted.
    def good(url, **_kw):
        if "venue=2257" in url:
            return FakeResponse(payload=venue_payload, url=url)
        raise RuntimeError("skip")

    kept = scraper.scrape_dobbs(today=TODAY, getter=good)
    assert len(kept) == 9


def test_dobbs_fetch_failure_raises_for_fallback():
    def getter(_url, **_kw):
        raise RuntimeError("boerne life down")

    try:
        scraper.scrape_dobbs(today=TODAY, getter=getter)
        assert False, "expected DOBBS fetch failure to raise"
    except RuntimeError as e:
        assert "venue sources failed" in str(e)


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


def _cached(venue, act, area):
    return {
        "date": "2027-01-02", "venue": venue, "act": act,
        "area": area, "category": "Music", "time": "9pm",
        "ticket": "", "source": "", "price": "Free",
    }


def _assert_fallback(venue, fn, prev):
    rows, health = scraper.run_job(
        [venue],
        fn,
        prev,
        {venue: {"last_ok": "2026-12-28T06:00:00-06:00"}},
        "2027-01-01",
        "2027-02-20",
        "2027-01-01T07:00:00-06:00",
    )
    assert health[venue]["status"] == "fallback"
    assert rows[0]["act"] == prev[venue][0]["act"]


def test_new_scrapers_preserve_cached_events_on_fetch_and_markup_failures():
    prev = {
        BARONS: [_cached(BARONS, "Cached Club Show", "Fredericksburg")],
        DOBBS: [_cached(DOBBS, "Cached Dobbs Show", "Boerne")],
    }

    def boom(message):
        def getter(*_a, **_k):
            raise RuntimeError(message)
        return getter

    class EmptyResponse:
        text = ""
        url = ""

        def json(self):
            return {}

    _assert_fallback(
        BARONS,
        lambda: scraper.scrape_barons_creekside(today=TODAY, getter=boom("403")),
        prev,
    )
    _assert_fallback(
        BARONS,
        lambda: scraper.scrape_barons_creekside(today=TODAY, getter=boom("timeout")),
        prev,
    )
    _assert_fallback(
        BARONS,
        lambda: scraper.scrape_barons_creekside(today=TODAY, getter=lambda *_a, **_k: EmptyResponse()),
        prev,
    )
    _assert_fallback(
        BARONS,
        lambda: scraper.scrape_barons_creekside(
            today=TODAY,
            getter=lambda *_a, **_k: type("R", (), {"text": "<html>changed club markup</html>"})(),
        ),
        prev,
    )
    _assert_fallback(
        DOBBS,
        lambda: scraper.scrape_dobbs(today=TODAY, getter=boom("403")),
        prev,
    )
    _assert_fallback(
        DOBBS,
        lambda: scraper.scrape_dobbs(today=TODAY, getter=boom("timeout")),
        prev,
    )
    _assert_fallback(
        DOBBS,
        lambda: scraper.scrape_dobbs(today=TODAY, getter=lambda *_a, **_k: EmptyResponse()),
        prev,
    )
    _assert_fallback(
        DOBBS,
        lambda: scraper.scrape_dobbs(
            today=TODAY,
            getter=lambda url, **_k: type("R", (), {"text": "<html>changed calendar</html>", "url": url, "json": lambda self: {}})(),
        ),
        prev,
    )


def _stored_dobbs(count=9):
    rows = []
    for idx in range(count):
        rows.append({
            "date": "2027-01-%02d" % (idx + 2),
            "venue": DOBBS,
            "act": "Stored Show %d" % (idx + 1),
            "area": "Boerne",
            "category": "Music",
            "time": "9pm",
            "ticket": "",
            "source": "",
            "price": "",
        })
    return rows


def test_dobbs_shrink_guards_preserve_stored_nine():
    stored = _stored_dobbs(9)
    prev = {DOBBS: stored}

    class FakeResponse:
        def __init__(self, payload=None, text="", url=""):
            self._payload = payload
            self.text = text
            self.url = url

        def json(self):
            return self._payload

    def empty_tribe(url, **_kw):
        if "venue=2257" in url:
            return FakeResponse(payload={"events": []}, url=url)
        raise RuntimeError("other sources down")

    _assert_fallback(
        DOBBS,
        lambda: scraper.scrape_dobbs(today=TODAY, getter=empty_tribe, stored=stored),
        prev,
    )

    def stale_venue_page(url, **_kw):
        if "venue=2257" in url:
            raise RuntimeError("tribe down")
        if "ical=1" in url:
            raise RuntimeError("ical down")
        if "venue/salvador-dobbs" in url:
            return FakeResponse(
                text="<html><body><h1>Salvador DOBBS</h1><p>Hours and menu</p></body></html>",
                url=url,
            )
        raise RuntimeError("live page down")

    _assert_fallback(
        DOBBS,
        lambda: scraper.scrape_dobbs(today=TODAY, getter=stale_venue_page, stored=stored),
        prev,
    )

    live_html = (FIX / "boernelife_live_music_jsonld.html").read_text(encoding="utf-8")

    def general_only(url, **_kw):
        if "live-music-boerne" in url:
            return FakeResponse(text=live_html, url=url)
        raise RuntimeError("structured sources down")

    _assert_fallback(
        DOBBS,
        lambda: scraper.scrape_dobbs(today=TODAY, getter=general_only, stored=stored),
        prev,
    )

    shrunk = {
        "events": [
            event for event in _dobbs_tribe()["events"]
            if "Billy Snipes" in event.get("title", "")
            or "Brad Blackburn" in event.get("title", "")
            or "Sean Slater" in event.get("title", "")
        ]
    }

    def half_or_less(url, **_kw):
        if "venue=2257" in url:
            return FakeResponse(payload=shrunk, url=url)
        raise RuntimeError("skip")

    _assert_fallback(
        DOBBS,
        lambda: scraper.scrape_dobbs(today=TODAY, getter=half_or_less, stored=stored),
        prev,
    )
    assert len(prev[DOBBS]) == 9


def _insert_scrape_event(venue, area, act, date, time="9pm"):
    import db
    db.execute(
        """INSERT INTO events(slug, date, venue, area, group_name, category, act, time, ticket, source,
           price, description, origin, status, featured, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?, 'scrape', 'live', 0, ?)""",
        (
            "%s-%s" % (date, act.lower().replace(" ", "-")),
            date, venue, area, area, "Music", act, time,
            "https://example.com", "https://example.com", "", "",
            store.now_iso(),
        ),
    )


def _stub_other_scrapers(monkeypatch):
    noop = lambda *a, **k: []
    for name in (
        "scrape_gruene_hall", "scrape_ical_venue", "scrape_bevy", "scrape_duck", "scrape_pearl",
        "scrape_comfort", "scrape_bending_branch", "scrape_floores", "scrape_josabis", "scrape_sams",
        "scrape_freeroam", "scrape_siobhain", "scrape_whitewater", "scrape_tapatio", "scrape_cave",
        "scrape_market_days", "scrape_cibolo_farmers_market", "scrape_boerne_farmers_market",
        "scrape_gruene_market_days", "scrape_nb_farmers_market", "scrape_fbg_trade_days",
        "scrape_helotes_marketplace", "scrape_bandera_market_days", "scrape_11th_street",
        "scrape_longhorn", "scrape_wildhorse", "scrape_flying_l", "scrape_luckenbach",
        "scrape_hondos", "scrape_crossroads", "scrape_rockbox", "scrape_altstadt",
        "scrape_hilltop", "scrape_albert", "collect_visit_bandera_pdf",
    ):
        if name == "collect_visit_bandera_pdf":
            monkeypatch.setattr(scraper, name, lambda *a, **k: ([], {}))
        else:
            monkeypatch.setattr(scraper, name, noop)


def test_collect_uses_db_prev_events_when_events_json_is_stale(client, monkeypatch, tmp_path):
    today = catalog.today_ct()
    stored_barons = []
    stored_dobbs = []
    for idx in range(14):
        day = (today + dt.timedelta(days=idx)).isoformat()
        act = "Barons Stored %d" % (idx + 1)
        _insert_scrape_event(BARONS, "Fredericksburg", act, day, "6:30pm")
        stored_barons.append(act)
    for idx in range(9):
        day = (today + dt.timedelta(days=idx + 1)).isoformat()
        act = "Dobbs Stored %d" % (idx + 1)
        _insert_scrape_event(DOBBS, "Boerne", act, day, "9pm")
        stored_dobbs.append(act)

    stale = tmp_path / "events.json"
    stale.write_text('{"events": [], "venue_health": {}}\n', encoding="utf-8")
    monkeypatch.setattr(scraper, "BASE", tmp_path)
    _stub_other_scrapers(monkeypatch)

    partial_barons = """
    <html><body><h1>The Club at Barons CreekSide</h1>
    <p>Fri Jan 1: Only One Show</p>
    <p>Sat Jan 2: Only Two Show</p>
    <p>Thu Jan 7: Only Three Show</p>
    </body></html>
    """
    # Keep the partial Barons dates inside the live window regardless of weekday roll.
    partial_barons = """
    <html><body><h1>The Club at Barons CreekSide</h1>
    <p>%s</p><p>%s</p><p>%s</p>
    </body></html>
    """ % tuple(
        "%s %s %d: Partial Barons %d" % (
            (today + dt.timedelta(days=offset)).strftime("%a"),
            (today + dt.timedelta(days=offset)).strftime("%b"),
            (today + dt.timedelta(days=offset)).day,
            offset + 1,
        )
        for offset in range(3)
    )

    class FakeResponse:
        def __init__(self, payload=None, text="", url=""):
            self._payload = payload
            self.text = text
            self.url = url

        def json(self):
            return self._payload

    partial_tribe = {
        "events": [
            {
                "title": "Live Music with Partial Act %d at Salvador DOBBS" % idx,
                "start_date": "%s 21:00:00" % (today + dt.timedelta(days=idx + 1)).isoformat(),
                "all_day": False,
                "url": "https://theboernelife.com/events/partial-%d/" % idx,
                "categories": [{"name": "Music"}],
                "venue": {"id": 2257, "venue": "Salvador DOBBS"},
            }
            for idx in range(4)
        ]
    }

    def fake_fetch(url, ua=None, accept=None, timeout=30, attempts=3):
        if "baronscreekside.com" in url:
            return FakeResponse(text=partial_barons, url=url)
        if "venue=2257" in url:
            return FakeResponse(payload=partial_tribe, url=url)
        raise RuntimeError("unexpected live fetch %s" % url)

    monkeypatch.setattr(scraper, "fetch_polite", fake_fetch)
    prev_events, prev_health = store.previous_from_db()
    assert len(prev_events.get(BARONS) or []) == 14
    assert len(prev_events.get(DOBBS) or []) == 9
    payload = scraper.collect(prev_events=prev_events, prev_health=prev_health)
    barons_acts = [row["act"] for row in payload["events"] if row["venue"] == BARONS]
    dobbs_acts = [row["act"] for row in payload["events"] if row["venue"] == DOBBS]
    assert payload["venue_health"][BARONS]["status"] == "fallback"
    assert payload["venue_health"][DOBBS]["status"] == "fallback"
    assert sorted(barons_acts) == sorted(stored_barons)
    assert sorted(dobbs_acts) == sorted(stored_dobbs)
    assert "Partial Barons 1" not in barons_acts
    assert "Partial Act 0" not in " ".join(dobbs_acts)


def test_collect_accepts_one_or_two_cancellations(client, monkeypatch):
    today = catalog.today_ct()
    for idx in range(9):
        _insert_scrape_event(
            DOBBS, "Boerne", "Dobbs Stored %d" % (idx + 1),
            (today + dt.timedelta(days=idx + 1)).isoformat(),
        )
    _stub_other_scrapers(monkeypatch)
    monkeypatch.setattr(scraper, "scrape_barons_creekside", lambda *a, **k: [])

    def tribe_with(count):
        payload = {
            "events": [
                {
                    "title": "Live Music with Kept Act %d at Salvador DOBBS" % idx,
                    "start_date": "%s 21:00:00" % (today + dt.timedelta(days=idx + 1)).isoformat(),
                    "all_day": False,
                    "url": "https://theboernelife.com/events/kept-%d/" % idx,
                    "categories": [{"name": "Music"}],
                    "venue": {"id": 2257, "venue": "Salvador DOBBS"},
                }
                for idx in range(count)
            ]
        }

        class FakeResponse:
            def __init__(self):
                self.url = "https://theboernelife.com/wp-json/tribe/events/v1/events/?venue=2257"
                self.text = ""

            def json(self):
                return payload

        monkeypatch.setattr(scraper, "fetch_polite", lambda *a, **k: FakeResponse())
        prev_events, prev_health = store.previous_from_db()
        return scraper.collect(prev_events=prev_events, prev_health=prev_health)

    eight = tribe_with(8)
    eight_acts = [row["act"] for row in eight["events"] if row["venue"] == DOBBS]
    assert eight["venue_health"][DOBBS]["status"] == "ok"
    assert len(eight_acts) == 8
    assert "Kept Act 0" in eight_acts

    seven = tribe_with(7)
    seven_acts = [row["act"] for row in seven["events"] if row["venue"] == DOBBS]
    assert seven["venue_health"][DOBBS]["status"] == "ok"
    assert len(seven_acts) == 7
