import datetime
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import scraper

FIX = pathlib.Path(__file__).parent / "fixtures"

# Representative iCal covering every filter branch (real feed structures)
SAMPLE = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//test//EN
BEGIN:VEVENT
DTSTART;TZID=America/Chicago:20260620T190000
SUMMARY:Hunter Hicks
CATEGORIES:Free Event
URL:https://gruenehall.com/event/hunter-hicks/
LOCATION:Gruene Hall
END:VEVENT
BEGIN:VEVENT
DTSTART;TZID=America/Chicago:20260623T180000
SUMMARY:Swing Dance Lessons
CATEGORIES:Free Event
LOCATION:Gruene Hall
END:VEVENT
BEGIN:VEVENT
DTSTART;TZID=America/Chicago:20260627T210000
SUMMARY:Cooder Graw
CATEGORIES:Ticketed Event
LOCATION:Gruene Hall
END:VEVENT
END:VCALENDAR"""

PEARL = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//test//EN
BEGIN:VEVENT
DTSTART;TZID=America/Chicago:20260620T090000
SUMMARY:Farmers Market
CATEGORIES:Community,Markets
LOCATION:Pearl
END:VEVENT
BEGIN:VEVENT
DTSTART;TZID=America/Chicago:20260622T200000
SUMMARY:Phantom Planet & Augustana
CATEGORIES:Music,Stable Hall
LOCATION:Stable Hall\\, 307 Pearl Parkway
END:VEVENT
BEGIN:VEVENT
DTSTART;TZID=America/Chicago:20260622T180000
SUMMARY:Amor X Pearl Cycle & Bootcamp Classes
CATEGORIES:Community,Fitness
LOCATION:Pearl Park
END:VEVENT
BEGIN:VEVENT
DTSTART;TZID=America/Chicago:20260623T190000
SUMMARY:Two-Step Tuesdays at Stable Hall
CATEGORIES:Community,Music,Stable Hall
LOCATION:Stable Hall
END:VEVENT
END:VCALENDAR"""


def run(cfgname, text):
    cfg = next(c for c in scraper.ICAL_VENUES if c["venue"] == cfgname)
    raw = scraper.parse_ical(text)
    kept = []
    for ev in raw:
        if not ev["summary"]:
            continue
        if not scraper.keep(ev, cfg):
            continue
        cat = cfg["category"]
        if cfg["venue"] == "The Pearl":
            cat = "Music" if "stable hall" in ev["location"].lower() else "Festival/Market"
        kept.append((ev["summary"], cat, scraper.fmt_time(ev), scraper.price_from(ev)))
    return kept


def test_gruene_filter_and_price():
    gh = run("Gruene Hall", SAMPLE)
    assert [k[0] for k in gh] == ["Hunter Hicks", "Cooder Graw"]
    assert gh[0][3] == "Free" and gh[1][3] == "Ticketed"


def test_pearl_include_exclude_and_category():
    pearl = run("The Pearl", PEARL)
    names = [k[0] for k in pearl]
    assert "Farmers Market" in names
    assert "Phantom Planet & Augustana" in names
    assert "Amor X Pearl Cycle & Bootcamp Classes" not in names
    assert "Two-Step Tuesdays at Stable Hall" not in names
    cats = dict((n, c) for n, c, _, _ in pearl)
    assert cats["Phantom Planet & Augustana"] == "Music"
    assert cats["Farmers Market"] == "Festival/Market"


def test_comfort_keeps_target_venues_and_filters_noise():
    rows = scraper.parse_comfort_ics((FIX / "comfort.ics").read_text(encoding="utf-8"))
    venues = {r["venue"] for r in rows}
    assert venues <= {"Cocky Rooster Bar", "8th Street Market", "Bending Branch Winery"}
    acts = " ".join(r["act"].lower() for r in rows)
    assert "singing water" not in acts
    assert "siobhain" not in acts
    assert "library" not in acts
    assert "isd" not in acts
    assert any(r["venue"] == "Cocky Rooster Bar" for r in rows)
    # UTC timestamps convert to America/Chicago calendar dates.
    nye = [r for r in rows if "new year" in r["act"].lower()]
    assert nye and nye[0]["date"] == "2026-12-31"


def test_floores_skips_bbq_lunch_and_marks_dine_and_dance_free():
    rows = scraper.parse_floores((FIX / "floores.html").read_text(encoding="utf-8"))
    assert rows
    assert not any("reese" in r["act"].lower() for r in rows)
    dine = [r for r in rows if "dine and dance" in r["act"].lower()]
    assert dine and all(r["price"] == "Free" for r in dine)
    assert any("Doors" in r["time"] and "Start" in r["time"] for r in rows)


def test_sams_wp_html_parses_seetickets_cards():
    rows = scraper.parse_sams((FIX / "sams_wp.json").read_text(encoding="utf-8"), today=datetime.date(2026, 12, 27))
    assert len(rows) >= 10
    assert rows[0]["venue"] == "Sam's Burger Joint"
    assert rows[0]["date"] == "2026-12-27"
    assert "Doors" in rows[0]["time"]
    assert rows[0]["ticket"].startswith("https://wl.seetickets.us/")


def test_freeroam_dedupes_by_link():
    html = (FIX / "freeroam.html").read_text(encoding="utf-8")
    rows = scraper.parse_freeroam(html)
    links = [r["ticket"] for r in rows]
    assert links
    assert len(links) == len(set(links))
    assert html.count("/events/saturday-live-music--hank-billings") >= 2


def test_siobhain_trusts_structured_date_over_description():
    html = (FIX / "siobhain.html").read_text(encoding="utf-8")
    rows = scraper.parse_siobhain(html)
    assert [(r["date"], r["act"]) for r in rows] == [
        ("2027-01-14", "Steak Night Social"),
        ("2027-01-20", "Loteria & Lunch"),
        ("2027-01-28", "Steak Night Social"),
    ]
    # Description text on the Jan 28 card still says December 10th.
    assert "December 10th" in html
    assert rows[-1]["date"] == "2027-01-28"
    assert rows[0]["time"] == "6pm–9pm"


def test_whitewater_zero_shows_is_clean():
    rows = scraper.parse_whitewater((FIX / "whitewater.html").read_text(encoding="utf-8"))
    assert rows == []


def test_whitewater_parses_show_cards_when_present():
    rows = scraper.parse_whitewater((FIX / "whitewater_past.html").read_text(encoding="utf-8"))
    assert rows
    assert rows[0]["act"].startswith("DYLAN GOSSETT")
    assert rows[0]["date"] == "2026-08-29"


def test_singing_water_jsonld_fallback():
    cfg = next(c for c in scraper.ICAL_VENUES if c["venue"] == "Singing Water Vineyards")
    rows = scraper.parse_boernelife_jsonld((FIX / "singing_water.html").read_text(encoding="utf-8"), cfg)
    assert len(rows) >= 5
    assert rows[0]["date"] == "2026-12-27"
    assert rows[0]["time"] == "1pm"


def test_bevy_empty_listing_is_ok():
    cfg = next(c for c in scraper.ICAL_VENUES if c["venue"] == "The Bevy Hotel")
    html = (FIX / "bevy.html").read_text(encoding="utf-8")
    rows = scraper.parse_boernelife_jsonld(html, cfg)
    assert rows == []
    assert "0 events found" in html.lower()


def test_krauses_ical():
    cfg = next(c for c in scraper.ICAL_VENUES if c["venue"] == "Krause's Cafe")
    rows = scraper.scrape_ical_venue(cfg, (FIX / "krauses.ics").read_text(encoding="utf-8"))
    assert any(r["act"] == "Hannah Swann" and r["date"] == "2026-12-27" for r in rows)


def test_cave_sidebar_dates():
    rows = scraper.parse_cave_month((FIX / "cave_jan.html").read_text(encoding="utf-8"))
    assert any(r["date"] == "2027-01-16" and "Strings" in r["act"] for r in rows)
    assert all(r["date"] >= "2027-01-01" for r in rows)


def test_market_days_second_weekend_window():
    rows = scraper.parse_market_days(datetime.date(2026, 12, 27))
    assert rows
    assert rows[0]["date"] == "2027-02-13"
    assert rows[1]["date"] == "2027-02-14"
    assert all(r["price"] == "Free" for r in rows)


def test_tapatio_down_raises_without_crashing_parser_contract():
    html = (FIX / "tapatio.html").read_text(encoding="utf-8")
    try:
        scraper.parse_tapatio(html, 403)
        assert False, "expected Tapatio outage"
    except scraper._TapatioLooksDown:
        pass


def test_window_excludes_yesterday_and_beyond_horizon():
    today = datetime.date(2026, 12, 27)
    lo = today.isoformat()
    hi = (today + datetime.timedelta(days=scraper.HORIZON_DAYS)).isoformat()
    rows = [
        {"date": "2026-12-26", "venue": "A", "act": "Yesterday"},
        {"date": "2026-12-27", "venue": "A", "act": "Today"},
        {"date": hi, "venue": "A", "act": "Edge"},
        {"date": "2027-03-01", "venue": "A", "act": "Too far"},
    ]
    kept = [r for r in rows if scraper.in_window(r, lo, hi)]
    assert [r["act"] for r in kept] == ["Today", "Edge"]


def test_dedupe_by_date_venue_act():
    rows = [
        {"date": "2026-12-27", "venue": "Free Roam Brewing Company", "act": "Hank Billings", "time": "6pm"},
        {"date": "2026-12-27", "venue": "Free Roam Brewing Company", "act": "Hank Billings", "time": "6pm"},
        {"date": "2026-12-27", "venue": "Free Roam Brewing Company", "act": "Other", "time": "7pm"},
    ]
    out = scraper.dedupe(rows)
    assert len(out) == 2


def test_venue_health_fallback_keeps_unexpired_rows(monkeypatch):
    prev = {
        "Tapatio Springs Resort": [
            {"date": "2026-12-20", "venue": "Tapatio Springs Resort", "act": "Expired", "time": "", "area": "Boerne"},
            {"date": "2026-12-28", "venue": "Tapatio Springs Resort", "act": "Still good", "time": "6pm", "area": "Boerne"},
        ]
    }
    prev_health = {"Tapatio Springs Resort": {"last_ok": "2026-12-20T06:00:00-06:00"}}

    def boom():
        raise RuntimeError("403 down")

    rows, health = scraper.run_job(
        ["Tapatio Springs Resort"], boom, prev, prev_health,
        "2026-12-27", "2027-02-15", "2026-12-27T06:00:00-06:00",
    )
    assert [r["act"] for r in rows] == ["Still good"]
    h = health["Tapatio Springs Resort"]
    assert h["status"] == "fallback"
    assert h["count"] == 1
    assert h["last_ok"] == "2026-12-20T06:00:00-06:00"
    assert "403" in h["error"]


def test_hero_count_ignores_yesterday():
    import build_site
    events = [
        {"date": "2026-12-26", "venue": "A"},
        {"date": "2026-12-27", "venue": "A"},
        {"date": "2026-12-28", "venue": "B"},
    ]
    upcoming = build_site.upcoming_events(events, datetime.date(2026, 12, 27))
    assert len(upcoming) == 2
