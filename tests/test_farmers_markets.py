import datetime as dt
import json
import pathlib

import catalog
import scraper
import seo
import store

FIX = pathlib.Path(__file__).parent / "fixtures"
TODAY = dt.date(2026, 12, 29)
CIBOLO = "Cibolo Farmers Market at Herff Farm"
BOERNE_FM = "Boerne Farmers Market"


def _cibolo_ical():
    return (FIX / "cibolo_herff_farmers_market.ics").read_text(encoding="utf-8")


def _boerne_fm_ical():
    return (FIX / "boerne_farmers_market.ics").read_text(encoding="utf-8")


def test_cibolo_ical_keeps_dated_open_saturdays_and_drops_other_markets():
    parsed = scraper.parse_cibolo_ical(_cibolo_ical(), today=TODAY)
    assert [row["date"] for row in parsed] == [
        "2027-01-16", "2027-01-23", "2027-01-30", "2027-02-06", "2027-02-13",
    ]
    rows = scraper.scrape_cibolo_farmers_market(today=TODAY, ical_text=_cibolo_ical())
    dates = [row["date"] for row in rows]
    assert dates == ["2027-01-16", "2027-01-23", "2027-01-30", "2027-02-06", "2027-02-13"]
    assert all(row["venue"] == CIBOLO for row in rows)
    assert all(row["area"] == "Boerne" for row in rows)
    assert all(row["category"] == "Festival/Market" for row in rows)
    assert all(row["price"] == "Free" for row in rows)
    assert all(row["time"] == "9am–1pm" for row in rows)
    assert all(row["act"] == "Farmers Market at Herff Farm" for row in rows)
    assert "2027-01-02" not in dates
    assert "2027-01-09" not in dates
    assert scraper.scrape_cibolo_farmers_market.last_counts["scraped"] == 5
    assert scraper.scrape_cibolo_farmers_market.last_counts["generated"] == 0
    assert all(row["venue"] != "Boerne Market Days" for row in rows)
    assert all(row["venue"] != BOERNE_FM for row in rows)


def test_cibolo_html_fallback_parses_series_fixture():
    html = (FIX / "cibolo_herff_farmers_market.html").read_text(encoding="utf-8")
    parsed = scraper.parse_cibolo_html(html, today=TODAY)
    assert [row["date"] for row in parsed] == ["2027-01-16"]
    assert parsed[0]["venue"] == CIBOLO
    assert parsed[0]["category"] == "Festival/Market"
    rows = scraper.scrape_cibolo_farmers_market(today=TODAY, html=html)
    dates = [row["date"] for row in rows]
    assert "2027-01-16" in dates
    assert "2027-01-02" not in dates
    assert "2027-01-09" not in dates
    assert scraper.scrape_cibolo_farmers_market.last_counts["scraped"] == 1
    assert scraper.scrape_cibolo_farmers_market.last_counts["sparse"] is True


def test_cibolo_closures_never_emit_jan_2_or_jan_9_and_keep_jan_16():
    closures = scraper.load_market_closures()
    assert scraper.is_cibolo_closed("2027-01-02", closures=closures)
    assert scraper.is_cibolo_closed("2027-01-09", closures=closures)
    assert not scraper.is_cibolo_closed("2027-01-16", closures=closures)
    generated = scraper.generate_cibolo_saturdays(today=TODAY, closures=closures)
    dates = [row["date"] for row in generated]
    assert "2027-01-02" not in dates
    assert "2027-01-09" not in dates
    assert "2027-01-16" in dates
    empty = scraper.scrape_cibolo_farmers_market(
        today=TODAY,
        ical_text="BEGIN:VCALENDAR\nVERSION:2.0\nEND:VCALENDAR\n",
        closures=closures,
    )
    empty_dates = [row["date"] for row in empty]
    assert "2027-01-02" not in empty_dates
    assert "2027-01-09" not in empty_dates
    assert "2027-01-16" in empty_dates
    assert scraper.scrape_cibolo_farmers_market.last_counts["generated"] == len(empty)


def test_cibolo_sparse_listings_fill_open_saturdays_and_scraped_wins():
    sparse = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
DTSTART;TZID=America/Chicago:20270116T090000
SUMMARY:Farmers Market at Herff Farm
URL:https://theboernelife.com/events/farmers-market-at-herff-farm/2027-01-16/
END:VEVENT
END:VCALENDAR
"""
    rows = scraper.scrape_cibolo_farmers_market(today=TODAY, ical_text=sparse)
    by_date = {row["date"]: row for row in rows}
    assert "2027-01-16" in by_date
    assert by_date["2027-01-16"]["ticket"].startswith(
        "https://theboernelife.com/events/farmers-market-at-herff-farm/2027-01-16/"
    )
    assert "2027-01-23" in by_date
    assert by_date["2027-01-23"]["source"] == scraper.CIBOLO_WEBSITE
    assert "2027-01-02" not in by_date
    assert "2027-01-09" not in by_date
    counts = scraper.scrape_cibolo_farmers_market.last_counts
    assert counts["scraped"] == 1
    assert counts["generated"] >= 1
    assert counts["sparse"] is True


def test_cibolo_closure_file_lists_published_dates():
    payload = json.loads(
        (pathlib.Path(__file__).resolve().parents[1] / "data" / "market_closures.json").read_text(
            encoding="utf-8"
        )
    )
    closed = payload["cibolo_farmers_market_at_herff_farm"]["closed_dates"]
    for day in (
        "2026-07-04",
        "2026-10-03",
        "2026-11-28",
        "2026-12-19",
        "2026-12-26",
        "2027-01-02",
        "2027-01-09",
    ):
        assert day in closed


def test_boerne_fm_ical_uses_dated_tuesdays_and_ignores_other_markets():
    parsed = scraper.parse_boerne_fm_ical(_boerne_fm_ical(), today=TODAY)
    assert [row["date"] for row in parsed] == ["2026-12-29", "2027-01-05", "2027-01-12"]
    rows = scraper.scrape_boerne_farmers_market(today=TODAY, ical_text=_boerne_fm_ical())
    dates = [row["date"] for row in rows]
    assert dates == ["2026-12-29", "2027-01-05", "2027-01-12"]
    assert all(row["venue"] == BOERNE_FM for row in rows)
    assert all(row["area"] == "Boerne" for row in rows)
    assert all(row["category"] == "Festival/Market" for row in rows)
    assert all(row["price"] == "Free" for row in rows)
    assert all(row["time"] == "4pm–7pm" for row in rows)
    assert all(row["act"] == "Boerne Farmers Market" for row in rows)
    assert scraper.scrape_boerne_farmers_market.last_counts == {"scraped": 3, "generated": 0}
    assert all(row["venue"] != "Boerne Market Days" for row in rows)
    assert all(row["venue"] != CIBOLO for row in rows)


def test_boerne_fm_html_fallback_parses_venue_fixture():
    html = (FIX / "boerne_farmers_market.html").read_text(encoding="utf-8")
    parsed = scraper.parse_boerne_fm_html(html, today=TODAY)
    assert [row["date"] for row in parsed] == ["2026-12-29"]
    rows = scraper.scrape_boerne_farmers_market(today=TODAY, html=html)
    assert [row["date"] for row in rows] == ["2026-12-29"]
    assert rows[0]["venue"] == BOERNE_FM
    assert rows[0]["category"] == "Festival/Market"
    assert scraper.scrape_boerne_farmers_market.last_counts == {"scraped": 1, "generated": 0}


def test_boerne_fm_generates_tuesdays_only_when_source_has_none():
    rows = scraper.scrape_boerne_farmers_market(
        today=TODAY,
        ical_text="BEGIN:VCALENDAR\nVERSION:2.0\nEND:VCALENDAR\n",
    )
    assert rows
    assert all(dt.date.fromisoformat(row["date"]).weekday() == 1 for row in rows)
    assert rows[0]["date"] == "2026-12-29"
    assert scraper.scrape_boerne_farmers_market.last_counts["scraped"] == 0
    assert scraper.scrape_boerne_farmers_market.last_counts["generated"] == len(rows)


def test_boerne_fm_address_override_ignores_stale_listing_addresses():
    place = store.venue_record(BOERNE_FM)
    assert place["address"] == "157 S Main St, Boerne, TX 78006"
    assert place["website"] == "https://www.boernefm.com"
    assert place["kind"] == "market"
    assert "100 N Main" not in place["address"]
    assert "402 E Blanco" not in place["address"]
    rows = scraper.parse_boerne_fm_ical(_boerne_fm_ical(), today=TODAY)
    assert {row["date"] for row in rows} == {"2026-12-29", "2027-01-05", "2027-01-12"}
    cibolo = store.venue_record(CIBOLO)
    assert cibolo["address"] == "33 Herff Rd, Boerne, TX 78006"
    assert cibolo["website"] == "https://www.cibolo.org/farmers-market"
    assert cibolo["kind"] == "market"


def test_farmers_markets_are_excluded_from_spotlight():
    cibolo = {
        "slug": "cibolo-market",
        "date": "2027-01-16",
        "act": "Farmers Market at Herff Farm",
        "venue": CIBOLO,
        "area": "Boerne",
        "group": "Boerne",
        "category": "Festival/Market",
        "ticket": "https://www.cibolo.org/farmers-market",
    }
    midweek = {
        "slug": "boerne-fm",
        "date": "2027-01-16",
        "act": "Boerne Farmers Market",
        "venue": BOERNE_FM,
        "area": "Boerne",
        "group": "Boerne",
        "category": "Festival/Market",
        "ticket": "https://www.boernefm.com",
    }
    music = {
        "slug": "gruene",
        "date": "2027-01-16",
        "act": "Pat Green",
        "venue": "Gruene Hall",
        "area": "Gruene",
        "group": "Gruene / New Braunfels",
        "category": "Music",
        "ticket": "https://example.com/pat",
    }
    assert catalog._is_spotlight_filler(cibolo)
    assert catalog._is_spotlight_filler(midweek)
    picks = catalog.weekend_spotlight(
        [cibolo, midweek, music],
        [],
        today=dt.date(2027, 1, 15),
        limit=3,
    )
    slugs = [event["slug"] for event in picks]
    assert "cibolo-market" not in slugs
    assert "boerne-fm" not in slugs
    assert "gruene" in slugs


def test_farmers_market_venues_use_market_kind_and_localbusiness_jsonld():
    assert store.VENUE_META[CIBOLO]["kind"] == "market"
    assert store.VENUE_META[BOERNE_FM]["kind"] == "market"
    assert catalog.is_market_or_shop_venue(CIBOLO, kind="market")
    assert catalog.is_market_or_shop_venue(BOERNE_FM, kind="market")
    assert seo.venue_schema_type(CIBOLO) == "Place"
    assert seo.venue_schema_type(BOERNE_FM) == "Place"
    payload = seo.venues_jsonld(
        [
            {"venue": CIBOLO, "website": store.VENUE_META[CIBOLO]["website"], "address": store.VENUE_META[CIBOLO]["address"], "town": "Boerne"},
            {"venue": BOERNE_FM, "website": store.VENUE_META[BOERNE_FM]["website"], "address": store.VENUE_META[BOERNE_FM]["address"], "town": "Boerne"},
        ],
        "https://hillcountrybeat.com",
    )
    types = [item["item"]["@type"] for item in payload["itemListElement"]]
    assert types == ["LocalBusiness", "LocalBusiness"]
    assert "MusicVenue" not in types


def test_existing_boerne_life_parsers_do_not_assign_farmers_market_titles():
    bevy = next(cfg for cfg in scraper.ICAL_VENUES if cfg["venue"] == "The Bevy Hotel")
    duck = next(cfg for cfg in scraper.ICAL_VENUES if cfg["venue"] == "The Dodging Duck Brewhaus")
    singing = next(cfg for cfg in scraper.ICAL_VENUES if cfg["venue"] == "Singing Water Vineyards")
    text = (FIX / "bevy_farmers_market_misfile.ics").read_text(encoding="utf-8")
    for cfg in (bevy, duck, singing):
        rows = scraper.scrape_ical_venue(cfg, text=text)
        titles = [row["act"] for row in rows]
        venues = {row["venue"] for row in rows}
        assert "Farmers Market at Herff Farm" not in titles
        assert "Boerne Farmers Market" not in titles
        assert venues <= {cfg["venue"]}
        if cfg["venue"] == "The Bevy Hotel":
            assert "Live Music at The Bevy Hotel" in titles
            assert "Holiday Market at The Bevy Hotel" in titles
