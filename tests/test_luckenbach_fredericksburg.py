import datetime as dt
import json
import pathlib
from html import unescape

import catalog
import db
import scraper
import seo
import store

FIX = pathlib.Path(__file__).parent / "fixtures"
TODAY = dt.date(2026, 12, 29)
LUCKENBACH = "Luckenbach Texas"
HONDOS = "Hondo's on Main"
CROSSROADS = "Crossroads Saloon"
ROCKBOX = "Rockbox Theater"
ALTSTADT = "Altstadt Brewery"
HILLTOP = "Hill Top Cafe"
ALBERT = "Albert Dance Hall"


def _jsonld_blocks(html):
    blocks = []
    marker = 'application/ld+json">'
    rest = html
    while marker in rest:
        rest = rest.split(marker, 1)[1]
        raw, rest = rest.split("</script>", 1)
        blocks.append(json.loads(raw))
    return blocks


def _insert_event(**fields):
    payload = {
        "slug": fields["slug"],
        "date": fields.get("date") or catalog.today_ct().isoformat(),
        "venue": fields.get("venue") or LUCKENBACH,
        "area": fields.get("area") or "Luckenbach",
        "group_name": fields.get("group_name") or "Luckenbach",
        "category": fields.get("category") or "Music",
        "act": fields.get("act") or "Luckenbach Test Act",
        "time": fields.get("time") or "6pm",
        "ticket": fields.get("ticket") or "https://holdmyticket.com/event/468788",
        "source": fields.get("source") or scraper.LUCKENBACH_CALENDAR,
        "price": fields.get("price") or "Free",
        "description": fields.get("description") or "Dancehall fixture",
    }
    db.execute(
        """INSERT INTO events(slug, date, venue, area, group_name, category, act, time, ticket, source,
           price, description, origin, status, featured, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?, 'scrape', 'live', 0, ?)""",
        (
            payload["slug"], payload["date"], payload["venue"], payload["area"], payload["group_name"],
            payload["category"], payload["act"], payload["time"], payload["ticket"], payload["source"],
            payload["price"], payload["description"], store.now_iso(),
        ),
    )
    return payload


def test_town_order_places_luckenbach_and_fredericksburg_after_comfort():
    assert [town for town, _label in catalog.TOWNS] == [
        "Boerne",
        "Comfort",
        "Luckenbach",
        "Fredericksburg",
        "Gruene / New Braunfels",
        "Helotes",
        "Bandera",
        "North SA",
    ]
    assert [town["slug"] for town in seo.LANDING_TOWNS] == [
        "boerne",
        "comfort",
        "luckenbach",
        "fredericksburg",
        "gruene",
        "new-braunfels",
        "helotes",
        "bandera",
        "north-sa",
    ]
    assert catalog.TOWN_SLUGS["luckenbach"] == "Luckenbach"
    assert catalog.TOWN_SLUGS["fredericksburg"] == "Fredericksburg"
    albert = {"area": "Albert · near Fredericksburg", "group": "Fredericksburg", "venue": ALBERT}
    assert catalog.town_for(albert) == "Fredericksburg"
    assert catalog.city_for(albert) == "Albert · near Fredericksburg"
    assert seo.landing_slug_for(albert) == "fredericksburg"
    luck = {"area": "Luckenbach", "group": "Luckenbach", "venue": LUCKENBACH}
    assert catalog.town_for(luck) == "Luckenbach"
    assert seo.landing_slug_for(luck) == "luckenbach"


def test_luckenbach_and_fredericksburg_routes_sitemap_and_nearby(client, monkeypatch):
    monkeypatch.setenv("SITE_URL", "https://hillcountrybeat.com")
    luck = _insert_event(slug="luck-quincy-harper", act="Quincy Harper")
    fbg = _insert_event(
        slug="fbg-hondos-show",
        act="Ben Beckendorf",
        venue=HONDOS,
        area="Fredericksburg",
        group_name="Fredericksburg",
        source=scraper.HONDOS_CALENDAR,
        ticket="https://www.hondosonmain.com/calendar1/2026/12/29/ben-beckendorf",
    )
    albert = _insert_event(
        slug="albert-nye",
        act="NYE with Cody Widner and The Lonestar Souvenirs",
        venue=ALBERT,
        area="Albert · near Fredericksburg",
        group_name="Fredericksburg",
        source=scraper.ALBERT_CALENDAR,
        ticket="https://alberttexas.com/products/nye-with-cody-widner-and-the-lonestar-souvenirs-2",
        price="Ticketed",
        time="9pm",
    )

    luck_redirect = client.get("/luckenbach", follow_redirects=False)
    assert luck_redirect.status_code == 301
    assert luck_redirect.headers["location"].startswith("/venues/luckenbach-texas")
    luck_page = client.get("/venues/luckenbach-texas")
    fbg_page = client.get("/fredericksburg")
    assert luck_page.status_code == 200
    assert fbg_page.status_code == 200
    luck_html = unescape(luck_page.text)
    fbg_html = unescape(fbg_page.text)
    fbg_meta = seo.town_page("fredericksburg")
    assert "Luckenbach Texas is at 412 Luckenbach Town Loop, Fredericksburg, TX 78624, in Luckenbach." in luck_html
    assert fbg_meta["intro"] in fbg_html
    assert "Also nearby:" in fbg_html
    assert 'href="/venues/luckenbach-texas"' in fbg_page.text
    assert luck["act"] in luck_html
    assert fbg["act"] not in luck_html
    assert fbg["act"] in fbg_html
    assert albert["act"] in fbg_html
    assert luck["act"] not in fbg_html

    luck_blocks = _jsonld_blocks(luck_page.text)
    luck_graph = next(block for block in luck_blocks if "@graph" in block)
    luck_names = []
    for node in luck_graph["@graph"]:
        if node.get("@type") == "ItemList":
            for item in node.get("itemListElement") or []:
                luck_names.append((item.get("item") or {}).get("name") or item.get("name"))
    assert luck["act"] in luck_names
    fbg_list = next(block for block in _jsonld_blocks(fbg_page.text) if block.get("@type") == "ItemList")
    fbg_names = [item.get("name") for item in fbg_list["itemListElement"]]
    assert fbg["act"] in fbg_names
    assert albert["act"] in fbg_names

    sitemap = client.get("/sitemap.xml")
    assert sitemap.status_code == 200
    assert "/luckenbach</loc>" not in sitemap.text
    assert "/venues/luckenbach-texas</loc>" in sitemap.text
    assert "/fredericksburg</loc>" in sitemap.text
    llms = client.get("/llms.txt")
    assert "/venues/luckenbach-texas" in llms.text
    assert "/fredericksburg" in llms.text

    home = client.get("/").text
    assert 'href="/venues/luckenbach-texas"' in home
    assert 'href="/fredericksburg"' in home
    venues = unescape(client.get("/venues").text)
    assert LUCKENBACH in venues
    assert HONDOS in venues
    assert ALBERT in venues
    assert "Albert · near Fredericksburg" in venues
    assert "412 Luckenbach Town Loop, Fredericksburg, TX 78624" in venues
    assert "312 W Main St, Fredericksburg, TX 78624" in venues
    assert "5435 S RR 1623, Albert-Stonewall, TX 78671" in venues

    event_page = client.get(f"/event/{albert['slug']}")
    assert event_page.status_code == 200
    assert 'href="/fredericksburg"' in event_page.text
    assert "More in Fredericksburg" in event_page.text
    assert "Albert · near Fredericksburg" in unescape(event_page.text)


def test_luckenbach_parser_reads_price_free_sold_out_and_skips_filler():
    rows = scraper.parse_luckenbach_month((FIX / "luckenbach_jan_2027.js").read_text(encoding="utf-8"), today=TODAY)
    titles = [row["act"] for row in rows]
    assert "Hayden Whittington" in titles
    assert "Quincy Harper" in titles
    assert "Sally Cowan" in titles
    assert "Wade Bowen + Colton Mortensen Acoustic Performance" in titles
    assert "20th Annual Blues Festival" in titles
    assert "Cowboy Service" not in titles
    assert all("Closed" not in title and "Bar is Open" not in title for title in titles)
    by_act = {row["act"]: row for row in rows}
    assert by_act["Hayden Whittington"]["price"] == "Free"
    assert by_act["Hayden Whittington"]["description"] == "Acoustic Pickers Circle"
    assert by_act["Sally Cowan"]["description"] == "Acoustic Picckers Circle"
    assert by_act["Quincy Harper"]["price"] == "Free"
    assert by_act["Wade Bowen + Colton Mortensen Acoustic Performance"]["price"] == "$30"
    assert by_act["20th Annual Blues Festival"]["price"] == "$20 - $500"
    assert by_act["Wade Bowen + Colton Mortensen Acoustic Performance"]["ticket"] == "https://holdmyticket.com/event/468515"
    assert all(row["venue"] == LUCKENBACH and row["area"] == "Luckenbach" for row in rows)

    feb = scraper.parse_luckenbach_month((FIX / "luckenbach_feb_2027.js").read_text(encoding="utf-8"), today=TODAY)
    sold = next(row for row in feb if "Kin Faux" in row["act"])
    free = next(row for row in feb if "Christmas Bazaar" in row["act"])
    assert sold["price"] == "Sold out"
    assert free["price"] == "Free"


def test_luckenbach_scraper_fetches_four_months_and_dedupes(monkeypatch):
    jan = (FIX / "luckenbach_jan_2027.js").read_text(encoding="utf-8")
    feb = (FIX / "luckenbach_feb_2027.js").read_text(encoding="utf-8")
    fetched = []

    def getter(url, **_kw):
        fetched.append(url)
        if "currM=1&currY=2027" in url:
            return jan
        if "currM=2&currY=2027" in url:
            return feb
        month = "DECEMBER 2026" if "currM=12&" in url else "MARCH 2027"
        return (
            "var textdoc=\"<table id='miniCalTable'><tr><td>"
            "<span class='calTitle'>%s</span></td></tr></table>\";" % month
        )

    rows = scraper.scrape_luckenbach(today=TODAY, getter=getter)
    assert len(fetched) == 4
    assert all("hide_wrapper=true" in url and "getAllEvents=true" in url for url in fetched)
    assert ["currM=%s" % part.split("currM=")[1] for part in fetched] == [
        "currM=12&currY=2026",
        "currM=1&currY=2027",
        "currM=2&currY=2027",
        "currM=3&currY=2027",
    ]
    tickets = [row["ticket"] for row in rows]
    assert tickets.count("https://holdmyticket.com/event/468515") == 1
    assert any(row["act"] == "Hayden Whittington" for row in rows)
    assert any(row["price"] == "Sold out" for row in rows)


def test_hondos_parser_trusts_start_date_and_skips_closed():
    payload = json.loads((FIX / "hondos_dec_2026.json").read_text(encoding="utf-8"))
    rows = scraper.parse_hondos_month(payload, today=TODAY)
    titles = [row["act"] for row in rows]
    assert titles == ["Ben Beckendorf", "Anthony Garcia", "Train Wreck Shipping Company"] or set(titles) >= {
        "Ben Beckendorf", "Anthony Garcia", "Train Wreck Shipping Company",
    }
    assert "Closed for Christmas" not in titles
    ben = next(row for row in rows if row["act"] == "Ben Beckendorf")
    assert ben["date"] == "2026-12-29"
    assert ben["time"] == "7pm"
    assert ben["venue"] == HONDOS
    assert ben["ticket"].startswith("https://www.hondosonmain.com/")
    bam = [row for row in rows if row["act"] == "BAM & Guest"]
    assert all(row["date"] >= TODAY.isoformat() for row in bam)


def test_crossroads_parser_skips_friends_family_and_closures():
    payload = json.loads((FIX / "crossroads_calendar.json").read_text(encoding="utf-8"))
    rows = scraper.parse_crossroads(payload, today=TODAY)
    titles = [row["act"] for row in rows]
    assert "Friends & Family" not in titles
    assert "CLOSED FOR MAINTENANCE" not in titles
    assert "Rebecca Creek Songwriters Series" in titles
    assert "Corey Weaver" in titles
    corey = next(row for row in rows if row["act"] == "Corey Weaver")
    assert corey["date"] == "2027-01-01"
    assert corey["time"] == "9pm"
    assert corey["venue"] == CROSSROADS


def test_rockbox_and_hilltop_wix_parsers_skip_past_events():
    rock = scraper.parse_rockbox((FIX / "rockbox_events.html").read_text(encoding="utf-8"), today=TODAY)
    titles = [row["act"] for row in rock]
    assert "Past Tribute Night" not in titles
    assert "Chicago: Tribute by San Antonio Transit" in titles
    chicago = next(row for row in rock if row["act"].startswith("Chicago:"))
    assert chicago["date"] == "2027-01-09"
    assert chicago["time"] == "8pm"
    assert chicago["ticket"].startswith("https://www.prekindle.com/event/")
    comedy = next(row for row in rock if row["act"].startswith("Comedy Night"))
    assert comedy["category"] == "Theater/Arts"

    hill = scraper.parse_hilltop((FIX / "hilltop_events.html").read_text(encoding="utf-8"), today=TODAY)
    hill_titles = [row["act"] for row in hill]
    assert "Past Winterfest" not in hill_titles
    assert "Walt Wilkins at Hill Top Café" in hill_titles
    walt = next(row for row in hill if row["act"].startswith("Walt Wilkins"))
    assert walt["date"] == "2026-12-29"
    assert walt["ticket"] == "https://www.hilltopcafe.com/event-details/walt-wilkins-at-hill-top-cafe"
    assert walt["venue"] == HILLTOP


def test_altstadt_tribe_parser_reads_happening_fixture():
    payload = json.loads((FIX / "altstadt_tribe.json").read_text(encoding="utf-8"))
    rows = scraper.parse_tribe_rest(payload, scraper.ALTSTADT_CFG, today=TODAY)
    titles = [row["act"] for row in rows]
    assert titles[0] == "Dan Radin"
    assert "Des’ Electric Eclectics" in titles or "Des' Electric Eclectics" in titles
    assert all(row["venue"] == ALTSTADT and row["area"] == "Fredericksburg" for row in rows)
    assert rows[0]["time"] == "12pm"
    assert rows[0]["source"] == scraper.ALTSTADT_CALENDAR


def test_albert_parser_skips_past_and_closed_and_labels_area():
    rows = scraper.parse_albert((FIX / "albert_live_music.html").read_text(encoding="utf-8"), today=TODAY)
    titles = [row["act"] for row in rows]
    assert "Rawlyn Richter Open Pickers Circle" in titles
    assert "NYE with Cody Widner and The Lonestar Souvenirs" in titles
    assert "Closed for Christmas Day" not in titles
    rawlyn = next(row for row in rows if row["act"].startswith("Rawlyn"))
    nye = next(row for row in rows if row["act"].startswith("NYE"))
    assert rawlyn["date"] == "2026-12-30"
    assert rawlyn["price"] == "Free"
    assert rawlyn["time"] == "6pm"
    assert nye["date"] == "2026-12-31"
    assert nye["price"] == "Ticketed"
    assert nye["time"] == "9pm"
    assert all(row["venue"] == ALBERT for row in rows)
    assert all(row["area"] == "Albert · near Fredericksburg" for row in rows)
    assert catalog.town_for(rawlyn) == "Fredericksburg"


def test_new_scrapers_fail_soft_without_affecting_other_venues():
    prev = {
        LUCKENBACH: [{
            "date": "2026-12-30", "venue": LUCKENBACH, "act": "Cached Luckenbach",
            "area": "Luckenbach", "category": "Music", "time": "6pm",
            "ticket": "", "source": "", "price": "Free",
        }],
        HONDOS: [],
    }
    rows, health = scraper.run_job(
        [LUCKENBACH],
        lambda: (_ for _ in ()).throw(RuntimeError("holdmyticket down")),
        prev,
        {LUCKENBACH: {"last_ok": "2026-12-20T06:00:00-06:00"}},
        "2026-12-29",
        "2027-02-17",
        "2026-12-29T07:00:00-06:00",
    )
    assert health[LUCKENBACH]["status"] == "fallback"
    assert rows[0]["act"] == "Cached Luckenbach"

    empty, empty_health = scraper.run_job(
        [HONDOS],
        lambda: (_ for _ in ()).throw(RuntimeError("squarespace down")),
        prev,
        {},
        "2026-12-29",
        "2027-02-17",
        "2026-12-29T07:00:00-06:00",
    )
    assert empty == []
    assert empty_health[HONDOS]["status"] == "error"
