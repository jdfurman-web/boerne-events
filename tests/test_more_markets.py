import datetime as dt
import json
import pathlib

import catalog
import scraper
import seo
import store

FIX = pathlib.Path(__file__).parent / "fixtures"
SCHEDULES = json.loads(
    (pathlib.Path(__file__).resolve().parents[1] / "data" / "market_schedules.json").read_text(encoding="utf-8")
)

GRUENE = "Gruene Market Days"
NB = "New Braunfels Farmers Market"
FBG = "Fredericksburg Trade Days"
HELOTES = "Helotes MarketPlace"
BANDERA = "Bandera Market Days"
NEW_MARKETS = (GRUENE, NB, FBG, HELOTES, BANDERA)


def _html(name):
    return (FIX / name).read_text(encoding="utf-8")


def test_gruene_generation_uses_third_full_weekend_and_december_first_weekend():
    assert scraper.third_full_weekend_saturday(2027, 2) == dt.date(2027, 2, 20)
    assert scraper.first_full_weekend_saturday(2027, 12) == dt.date(2027, 12, 4)
    feb = scraper.generate_gruene_market_days(today=dt.date(2027, 2, 1))
    assert [row["date"] for row in feb] == ["2027-02-20", "2027-02-21", "2027-03-20", "2027-03-21"]
    january = scraper.generate_gruene_market_days(today=dt.date(2027, 1, 2))
    assert all(not row["date"].startswith("2027-01") for row in january)
    december = scraper.generate_gruene_market_days(today=dt.date(2027, 12, 1))
    assert [row["date"] for row in december] == ["2027-12-04", "2027-12-05"]
    assert all(row["time"] == "10am–5pm" for row in december)
    assert all(row["category"] == "Festival/Market" and row["price"] == "Free" for row in feb)


def test_gruene_scraped_dates_override_generated_fallback():
    rows = scraper.scrape_gruene_market_days(
        today=dt.date(2027, 2, 1),
        html=_html("gruene_market_days_override.html"),
    )
    assert [row["date"] for row in rows] == ["2027-02-13", "2027-02-14"]
    assert scraper.scrape_gruene_market_days.last_counts == {"scraped": 2, "generated": 0}
    posted = scraper.scrape_gruene_market_days(
        today=dt.date(2027, 2, 1),
        html=_html("gruene_market_days.html"),
    )
    assert [row["date"] for row in posted] == ["2027-02-20", "2027-02-21", "2027-03-20", "2027-03-21"]
    blocked = scraper.scrape_gruene_market_days(
        today=dt.date(2027, 2, 1),
        html="<html><title>Just a moment...</title></html>",
    )
    assert [row["date"] for row in blocked] == ["2027-02-20", "2027-02-21", "2027-03-20", "2027-03-21"]
    assert scraper.scrape_gruene_market_days.last_counts["generated"] == 4


def test_fbg_trade_days_scrapes_dated_weekends_with_sunday_hours():
    rows = scraper.scrape_fbg_trade_days(today=dt.date(2026, 12, 29), html=_html("fbg_trade_days.html"))
    assert [row["date"] for row in rows] == ["2027-01-15", "2027-01-16", "2027-01-17"]
    by_date = {row["date"]: row for row in rows}
    assert by_date["2027-01-15"]["time"] == "9am–5pm"
    assert by_date["2027-01-16"]["time"] == "9am–5pm"
    assert by_date["2027-01-17"]["time"] == "9am–4pm"
    assert all(row["venue"] == FBG and row["price"] == "Free" for row in rows)
    assert scraper.scrape_fbg_trade_days.last_counts == {"scraped": 3, "generated": 0}


def test_fbg_generation_is_fallback_only_and_includes_thanksgiving_weekend():
    generated = scraper.generate_fbg_trade_days(today=dt.date(2027, 11, 19))
    dates = [row["date"] for row in generated]
    assert dates[:3] == ["2027-11-19", "2027-11-20", "2027-11-21"]
    assert "2027-11-26" in dates and "2027-11-27" in dates and "2027-11-28" in dates
    scraped = scraper.scrape_fbg_trade_days(
        today=dt.date(2027, 11, 19),
        html=_html("fbg_trade_days.html"),
    )
    assert scraper.scrape_fbg_trade_days.last_counts["generated"] == 0
    assert "2027-11-26" in [row["date"] for row in scraped]


def test_nb_farmers_market_generates_weekly_saturdays_and_skips_past_holiday_nights():
    rows = scraper.scrape_nb_farmers_market(
        today=dt.date(2026, 12, 29),
        events_html=_html("nb_farmers_market_events_past.html"),
    )
    saturdays = [row for row in rows if row["act"] == "New Braunfels Farmers Market"]
    assert [row["date"] for row in saturdays] == [
        "2027-01-02", "2027-01-09", "2027-01-16", "2027-01-23",
        "2027-01-30", "2027-02-06", "2027-02-13",
    ]
    assert all(dt.date.fromisoformat(row["date"]).weekday() == 5 for row in saturdays)
    assert all(row["time"] == "9am–1pm" and row["price"] == "Free" for row in saturdays)
    assert all(row["act"] != "NBFM Holiday Market" for row in rows)
    assert scraper.scrape_nb_farmers_market.last_counts["scraped"] == 0
    assert scraper.scrape_nb_farmers_market.last_counts["generated"] == 7


def test_nb_holiday_market_is_kept_only_when_a_dated_listing_is_upcoming():
    rows = scraper.scrape_nb_farmers_market(
        today=dt.date(2026, 12, 29),
        events_html=_html("nb_farmers_market_events.html"),
    )
    holiday = [row for row in rows if row["act"] == "NBFM Holiday Market"]
    assert [row["date"] for row in holiday] == ["2027-01-06"]
    assert holiday[0]["time"] == "5pm–9pm"
    assert holiday[0]["venue"] == NB


def test_helotes_generates_2027_first_saturdays_and_skips_may_and_july():
    rows = scraper.scrape_helotes_marketplace(
        today=dt.date(2026, 12, 29),
        html=_html("helotes_marketplace_schedule.html"),
    )
    dates = [row["date"] for row in rows]
    assert dates == ["2027-01-02", "2027-02-06"]
    assert scraper.scrape_helotes_marketplace.last_counts["scraped"] == 0
    assert scraper.scrape_helotes_marketplace.last_counts["generated"] == 2
    may = scraper.scrape_helotes_marketplace(
        today=dt.date(2027, 4, 20),
        html=_html("helotes_marketplace_schedule.html"),
    )
    assert "2027-05-01" not in [row["date"] for row in may]
    assert "2027-06-05" in [row["date"] for row in may]
    july = scraper.scrape_helotes_marketplace(
        today=dt.date(2027, 6, 20),
        html=_html("helotes_marketplace_schedule.html"),
    )
    assert "2027-07-03" not in [row["date"] for row in july]
    assert "2027-08-07" in [row["date"] for row in july]


def test_helotes_scraped_2027_schedule_overrides_generated_skips():
    rows = scraper.scrape_helotes_marketplace(
        today=dt.date(2027, 4, 20),
        html=_html("helotes_marketplace_2027.html"),
    )
    dates = [row["date"] for row in rows]
    assert "2027-05-01" in dates
    assert "2027-07-03" not in dates
    assert scraper.scrape_helotes_marketplace.last_counts["scraped"] == 1


def test_bandera_uses_exact_posted_dates_and_does_not_invent_months():
    seed = SCHEDULES["bandera_market_days"]["seed_dates"]
    assert seed == [
        "2027-03-06", "2027-04-03", "2027-05-01", "2027-06-05",
        "2027-07-03", "2027-08-07", "2027-11-06", "2027-12-11",
    ]
    rows = scraper.scrape_bandera_market_days(
        today=dt.date(2027, 3, 1),
        html=_html("bandera_market_days.html"),
    )
    assert [row["date"] for row in rows] == ["2027-03-06", "2027-04-03"]
    assert all(row["time"] == "9am–4pm" for row in rows)
    assert scraper.scrape_bandera_market_days.last_counts["generated"] == 0
    parsed_all = []
    text = scraper._html_text(_html("bandera_market_days.html"))
    section = text[text.find("Coming in 2027"):]
    for month, day, year in __import__("re").findall(
        r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2}),\s+(2027)",
        section,
    ):
        parsed_all.append("%s-%02d-%02d" % (year, scraper.MONTH_NAME_TO_NUM[month.lower()], int(day)))
    assert parsed_all == seed
    fallback = scraper.scrape_bandera_market_days(
        today=dt.date(2027, 3, 1),
        html="<html><body>schedule unavailable</body></html>",
    )
    assert [row["date"] for row in fallback] == ["2027-03-06", "2027-04-03"]
    assert scraper.scrape_bandera_market_days.last_counts == {"scraped": 0, "generated": 2}
    later = scraper.seed_bandera_market_days(today=dt.date(2027, 10, 25))
    assert [row["date"] for row in later] == ["2027-11-06", "2027-12-11"]
    assert later[-1]["act"] == "Bandera Christmas Jubilee"
    assert all(not row["date"].startswith("2027-09") and not row["date"].startswith("2027-10") for row in later)
    assert all(not row["date"].startswith("2027-01") and not row["date"].startswith("2027-02") for row in later)


def test_new_markets_are_excluded_from_spotlight_and_use_localbusiness():
    music = {
        "slug": "gruene-hall",
        "date": "2027-01-16",
        "act": "Pat Green",
        "venue": "Gruene Hall",
        "area": "Gruene",
        "group": "Gruene / New Braunfels",
        "category": "Music",
        "ticket": "https://example.com/pat",
    }
    upcoming = [music]
    for index, venue in enumerate(NEW_MARKETS):
        event = {
            "slug": "market-%d" % index,
            "date": "2027-01-16",
            "act": venue,
            "venue": venue,
            "area": store.VENUE_META[venue]["town"],
            "group": store.VENUE_META[venue]["town"],
            "category": "Festival/Market",
            "ticket": store.VENUE_META[venue]["website"],
        }
        upcoming.append(event)
        assert catalog._is_spotlight_filler(event)
        assert store.VENUE_META[venue]["kind"] == "market"
        assert store.venue_record(venue)["address"]
        assert seo.venue_schema_type(venue) == "Place"
    picks = catalog.weekend_spotlight(upcoming, [], today=dt.date(2027, 1, 15), limit=3)
    slugs = [event["slug"] for event in picks]
    assert slugs == ["gruene-hall"]
    payload = seo.venues_jsonld(
        [
            {
                "venue": venue,
                "website": store.VENUE_META[venue]["website"],
                "address": store.VENUE_META[venue]["address"],
                "town": store.VENUE_META[venue]["town"],
            }
            for venue in NEW_MARKETS
        ],
        "https://hillcountrybeat.com",
    )
    assert [item["item"]["@type"] for item in payload["itemListElement"]] == ["LocalBusiness"] * 5
