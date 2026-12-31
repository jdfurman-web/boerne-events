import datetime as dt
import json
import pathlib

import catalog
import scraper

FIX = pathlib.Path(__file__).parent / "fixtures"
TODAY = dt.date(2026, 12, 31)


def test_tapatio_tribe_parser_keeps_dated_music_and_skips_happy_hour():
    payload = json.loads((FIX / "tapatio_tribe_music.json").read_text(encoding="utf-8"))
    rows = scraper.parse_tapatio_tribe(payload, today=TODAY)
    acts = [row["act"] for row in rows]
    assert "Daily Happy Hour" not in acts
    assert any("New Year" in act or "Bubbly" in act for act in acts)
    assert any("Valentine" in act for act in acts)
    assert any(row["act"] == "Name That Tune" and row["date"] == "2027-02-18" for row in rows)
    nye = next(row for row in rows if row["date"] == "2026-12-31")
    assert nye["venue"] == "Tapatio Springs Resort"
    assert nye["time"] == "6pm"
    assert nye["source"] == scraper.TAPATIO_URL
    assert all(row["date"] >= TODAY.isoformat() for row in rows)


def test_tapatio_scraper_reads_tribe_fixture_without_network():
    payload = json.loads((FIX / "tapatio_tribe_music.json").read_text(encoding="utf-8"))

    class Fake:
        def __init__(self, data):
            self._data = data
            self.text = json.dumps(data)

        def json(self):
            return self._data

    rows = scraper.scrape_tapatio(today=TODAY, getter=lambda url, **kw: Fake(payload))
    assert len(rows) >= 3
    assert all(row["venue"] == "Tapatio Springs Resort" for row in rows)


def test_bending_branch_parser_keeps_explicit_years_and_skips_closed_and_stale_potlucks():
    html = (FIX / "bending_branch_events.html").read_text(encoding="utf-8")
    parsed = scraper.parse_bending_branch_events(html, today=dt.date(2026, 12, 1))
    titles = {row["act"] for row in parsed}
    assert "Stockman Wine Social at Bending Branch Winery" in titles
    assert "CLOSED for Christmas" not in titles
    stockman = next(row for row in parsed if row["act"].startswith("Stockman"))
    assert stockman["date"] == "2026-12-18"
    assert stockman["time"] == "4:30pm–6:30pm"
    upcoming = scraper.parse_bending_branch_events(html, today=TODAY)
    assert upcoming == []
    stale = scraper.parse_bending_branch_events(html, today=dt.date(2026, 1, 1))
    assert any(row["date"] == "2026-01-07" and row["act"] == "Bending Branch Potluck" for row in stale)
    snippet = scraper.parse_bending_branch_events(
        (FIX / "bending_branch_stockman.html").read_text(encoding="utf-8"),
        today=dt.date(2026, 12, 1),
    )
    assert [row["date"] for row in snippet] == ["2026-12-18"]


def test_bending_branch_scraper_merges_official_page_and_chamber_ics():
    html = (FIX / "bending_branch_events.html").read_text(encoding="utf-8")
    ics = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
DTSTART;TZID=America/Chicago:20270109T180000
SUMMARY:Bending Branch Patio Music
LOCATION:Bending Branch Winery, Comfort
END:VEVENT
END:VCALENDAR
"""
    rows = scraper.scrape_bending_branch(today=TODAY, html=html, ics_text=ics)
    assert [(row["date"], row["act"]) for row in rows] == [("2027-01-09", "Bending Branch Patio Music")]
    assert rows[0]["venue"] == "Bending Branch Winery"


def test_pearl_tribe_and_stable_hall_parsers_keep_rooms_after_new_year():
    payload = json.loads((FIX / "pearl_tribe.json").read_text(encoding="utf-8"))
    cfg = next(c for c in scraper.ICAL_VENUES if c["venue"] == "The Pearl")
    tribe = scraper.parse_tribe_rest(payload, cfg, today=TODAY)
    acts = [row["act"] for row in tribe]
    assert "Pearl Ice Rink" not in acts
    assert "Pullman Market Run Club" not in acts
    assert any("Texases" in act for act in acts)
    assert any("Patty Griffin" in act for act in acts)
    assert any("Sternewirth" in act for act in acts)
    hall = scraper.parse_stable_hall_calendar(
        (FIX / "stable_hall_calendar.html").read_text(encoding="utf-8"),
        today=TODAY,
    )
    hall_acts = [row["act"] for row in hall]
    assert any("Mason Jennings" in act for act in hall_acts)
    assert any(row["date"] == "2027-02-04" for row in hall)
    assert all(row["date"] >= TODAY.isoformat() for row in hall)
    mason = next(row for row in hall if "Mason Jennings" in row["act"])
    assert mason["time"] == "7pm"
    assert mason["venue"] == "The Pearl"


def test_pearl_scraper_merges_tribe_and_stable_hall_without_network():
    payload = json.loads((FIX / "pearl_tribe.json").read_text(encoding="utf-8"))
    hall = (FIX / "stable_hall_calendar.html").read_text(encoding="utf-8")

    class Fake:
        def __init__(self, data=None, text=""):
            self._data = data
            self.text = text

        def json(self):
            return self._data

    def getter(url, **kw):
        if "wp-json" in url:
            return Fake(data=payload)
        return Fake(text=hall)

    rows = scraper.scrape_pearl(today=TODAY, getter=getter, stable_html=hall)
    dates = {row["date"] for row in rows}
    assert "2027-01-29" in dates
    assert "2027-02-04" in dates
    assert all(row["venue"] == "The Pearl" for row in rows)
    assert not any(row["act"] == "Pearl Ice Rink" for row in rows)
    nye = [row for row in rows if row["date"] == "2026-12-31" and "Texas" in row["act"]]
    assert len(nye) == 1


def test_longhorn_and_wildhorse_detail_pages_yield_dated_music():
    nye = scraper.parse_bandera_event_detail(
        (FIX / "visit_bandera_longhorn_nye.html").read_text(encoding="utf-8"),
        scraper.LONGHORN_VENUE,
        "https://www.banderacowboycapital.com/events/2026/nye-at-the-longhorn-in-bandera",
        today=TODAY,
        listing_date=dt.date(2026, 12, 31),
    )
    assert any(row["date"] == "2026-12-31" and "South Texas Bound" in row["act"] for row in nye)
    mardi = scraper.parse_bandera_event_detail(
        (FIX / "visit_bandera_longhorn_mardi_gras.html").read_text(encoding="utf-8"),
        scraper.LONGHORN_VENUE,
        "https://www.banderacowboycapital.com/events/2027/mardi-gras-weekend-at-the-longhorn",
        today=TODAY,
    )
    mardi_keys = {(row["date"], row["act"], row["time"]) for row in mardi}
    assert ("2027-01-28", "Choosin’ Texas featuring Mark Stewart", "7pm") in mardi_keys or any(
        row["date"] == "2027-01-28" and "Mark Stewart" in row["act"] for row in mardi
    )
    assert any(row["date"] == "2027-01-31" and "Ricky Adams" in row["act"] for row in mardi)
    horse = scraper.parse_bandera_event_detail(
        (FIX / "visit_bandera_wildhorse_nye.html").read_text(encoding="utf-8"),
        scraper.WILDHORSE_VENUE,
        "https://www.banderacowboycapital.com/events/2026/new-years-eve-at-wildhorse-saloon",
        today=TODAY,
        listing_date=dt.date(2026, 12, 31),
    )
    assert any(row["date"] == "2026-12-31" and "Mark Stewart" in row["act"] for row in horse)


def test_longhorn_location_listings_keep_upcoming_dated_events_only():
    html = (FIX / "visit_bandera_longhorn_location.html").read_text(encoding="utf-8")
    listings = scraper.parse_visit_bandera_location_listings(html)
    titles = [item["title"] for item in listings]
    assert "NYE at the Longhorn in Bandera" in titles
    assert "Mardi Gras Weekend at The Longhorn" in titles
    pages = {
        "https://www.banderacowboycapital.com/events/2026/nye-at-the-longhorn-in-bandera":
            (FIX / "visit_bandera_longhorn_nye.html").read_text(encoding="utf-8"),
        "https://www.banderacowboycapital.com/events/2027/mardi-gras-weekend-at-the-longhorn":
            (FIX / "visit_bandera_longhorn_mardi_gras.html").read_text(encoding="utf-8"),
    }
    rows = scraper.scrape_longhorn(
        today=TODAY,
        location_html=html,
        detail_getter=lambda url: pages.get(url, ""),
        pdf_bytes=(FIX / "visit_bandera_weekly_guide_nye_week.pdf").read_bytes(),
    )
    assert any(row["date"] == "2026-12-31" and "South Texas Bound" in row["act"] for row in rows)
    assert any(row["date"] == "2027-01-02" and "Bob Stewart" in row["act"] for row in rows)
    assert any(row["date"] == "2027-01-28" and "Mark Stewart" in row["act"] for row in rows)
    assert all(row["venue"] == scraper.LONGHORN_VENUE for row in rows)
    assert not any(row["act"].lower().startswith("doors open") for row in rows)


def test_wildhorse_scraper_uses_weekly_pdf_and_nye_page():
    html = (FIX / "visit_bandera_wildhorse_location.html").read_text(encoding="utf-8")
    pages = {
        "https://www.banderacowboycapital.com/events/2026/new-years-eve-at-wildhorse-saloon":
            (FIX / "visit_bandera_wildhorse_nye.html").read_text(encoding="utf-8"),
        "https://www.banderacowboycapital.com/events/2027/wildhorse-saloon-music-and-events":
            (FIX / "visit_bandera_wildhorse_january.html").read_text(encoding="utf-8"),
    }
    rows = scraper.scrape_wildhorse(
        today=TODAY,
        location_html=html,
        detail_getter=lambda url: pages.get(url, ""),
        pdf_bytes=(FIX / "visit_bandera_weekly_guide_nye_week.pdf").read_bytes(),
    )
    nye = [row for row in rows if row["date"] == "2026-12-31" and "Mark Stewart" in row["act"]]
    assert len(nye) == 1
    assert nye[0]["time"] == "8pm"
    assert any(row["date"] == "2027-01-02" and "Drugstore Cowboys" in row["act"] for row in rows)
    assert all(row["venue"] == scraper.WILDHORSE_VENUE for row in rows)
    # Month-span listing without per-night dates must not invent a January slate.
    assert not any(row["act"] == "Wildhorse Saloon Music and Events" for row in rows)


def test_junior_brown_override_sets_confirmed_showtime_and_price():
    rows = scraper.parse_11th_street((FIX / "11th_street_event_schedule.html").read_text(encoding="utf-8"))
    junior = next(row for row in rows if row["act"] == "Junior Brown")
    assert junior["date"] == "2026-12-31"
    assert junior["time"] == ""
    updated = scraper.apply_event_overrides(rows)
    junior = next(row for row in updated if row["act"] == "Junior Brown")
    assert junior["time"] == "Doors 7pm / 8pm"
    assert junior["price"] == "$25 GA, $35 day of show"
    assert catalog.parse_event_time(junior["time"]) == (20, 0)


def test_stale_longhorn_homepage_without_years_is_not_treated_as_upcoming():
    html = (FIX / "longhorn_homepage.html").read_text(encoding="utf-8")
    assert "10/23" in html
    assert "2027" not in html
    # Official homepage lists month/day only; scraper must not invent a year.
    listings = scraper.parse_visit_bandera_location_listings(html)
    assert listings == []
