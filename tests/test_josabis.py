import datetime as dt
import json
import pathlib

from html import unescape

import catalog
import scraper
import store

FIX = pathlib.Path(__file__).parent / "fixtures"
SEED = pathlib.Path(__file__).resolve().parents[1] / "data" / "josabis_2027.json"
TODAY = dt.date(2026, 12, 29)
VENUE = "Josabi's"


def _homepage():
    return (FIX / "josabis_homepage.html").read_text(encoding="utf-8")


def test_josabis_homepage_parser_reads_fixture_cards():
    rows = scraper.parse_josabis_homepage(_homepage(), today=TODAY)
    assert [row["date"] for row in rows] == ["2027-01-09", "2027-01-16", "2027-01-30"]
    by_date = {row["date"]: row for row in rows}
    assert by_date["2027-01-09"]["act"] == "POP PUNK NIGHT"
    assert by_date["2027-01-09"]["time"] == "8pm"
    assert "ANTHEM 182" in by_date["2027-01-09"]["description"]
    assert "TAKE THIS TO OUR GRAVE" in by_date["2027-01-09"]["description"]
    assert by_date["2027-01-09"]["ticket"] == "https://stubtree.com/#/showDetail/109"
    assert by_date["2027-01-16"]["act"] == "ROCK REVOLUTION NIGHT"
    assert by_date["2027-01-16"]["time"] == "8pm"
    assert by_date["2027-01-16"]["ticket"] == "https://stubtree.com/#/showDetail/33"
    assert by_date["2027-01-30"]["act"] == "ANOTHER NITE OUTSIDE OLD TOWN PART DOS"
    assert by_date["2027-01-30"]["time"] == "6:30pm"
    assert by_date["2027-01-30"]["ticket"] == "https://stubtree.com/#/showDetail/106"
    assert by_date["2027-01-30"]["category"] == "Community"
    assert all(row["venue"] == VENUE and row["area"] == "Helotes" for row in rows)
    assert by_date["2027-01-09"]["category"] == "Music"


def test_josabis_year_inference_uses_next_chicago_occurrence():
    assert scraper.infer_josabis_date(1, 9, today=TODAY) == dt.date(2027, 1, 9)
    assert scraper.infer_josabis_date(1, 9, today=dt.date(2027, 1, 9)) == dt.date(2027, 1, 9)
    assert scraper.infer_josabis_date(1, 9, today=dt.date(2027, 1, 10)) == dt.date(2028, 1, 9)
    html = """
    <html><body>
    <p>Josabi's</p>
    <p>LATE SUMMER NIGHT</p>
    <p>SAT AUG 8 AT 8 PM</p>
    <a href="https://stubtree.com/#/showDetail/1">TICKETS</a>
    </body></html>
    """
    rows = scraper.parse_josabis_homepage(html, today=dt.date(2026, 12, 29))
    assert rows[0]["date"] == "2027-08-08"
    rolled = scraper.parse_josabis_homepage(html, today=dt.date(2027, 8, 9))
    assert rolled[0]["date"] == "2028-08-08"


def test_josabis_parser_falls_back_to_homepage_without_event_link():
    html = """
    <html><body>
    <p>Josabi's outdoor concerts</p>
    <p>DESERT HIGHWAY</p>
    <p>(A TRIBUTE TO THE EAGLES)</p>
    <p>SAT FEB 6 AT 8 PM</p>
    <p>DOORS OPEN AT 6 PM</p>
    </body></html>
    """
    rows = scraper.parse_josabis_homepage(html, today=TODAY)
    assert len(rows) == 1
    assert rows[0]["ticket"] == "https://www.josabis.com"
    assert rows[0]["time"] == "8pm"


def test_josabis_seed_loading_keeps_blank_times_and_poster_acts():
    rows = scraper.load_josabis_seed(today=TODAY)
    payload = json.loads(SEED.read_text(encoding="utf-8"))
    assert len(payload["events"]) == 15
    assert len(rows) == 15
    assert all(row["venue"] == VENUE for row in rows)
    assert all(row["time"] == "" for row in rows)
    assert all(row["ticket"] == "https://www.josabis.com" for row in rows)
    by_date = {row["date"]: row for row in rows}
    assert by_date["2027-01-09"]["act"] == "Pop Punk Night"
    assert "Anthem 182" in by_date["2027-01-09"]["description"]
    assert "Fall Out Boy" in by_date["2027-01-09"]["description"]
    assert by_date["2027-01-30"]["category"] == "Community"
    assert "George Devore" in by_date["2027-01-30"]["description"]
    assert "Big C's BBQ Rescue" in by_date["2027-01-30"]["description"]
    assert by_date["2027-09-18"]["act"] == "Ozz and First Sting"
    later = scraper.load_josabis_seed(today=dt.date(2027, 1, 17))
    assert [row["date"] for row in later][0] == "2027-01-30"
    assert all(row["date"] >= "2027-01-17" for row in later)


def test_josabis_merge_scrape_wins_on_time_and_keeps_seed_acts():
    scraped = scraper.parse_josabis_homepage(_homepage(), today=TODAY)
    seed = scraper.load_josabis_seed(today=TODAY)
    merged = scraper.merge_josabis(scraped, seed, today=TODAY)
    by_date = {row["date"]: row for row in merged}
    assert by_date["2027-01-09"]["act"] == "POP PUNK NIGHT"
    assert by_date["2027-01-09"]["time"] == "8pm"
    assert by_date["2027-01-09"]["ticket"] == "https://stubtree.com/#/showDetail/109"
    assert by_date["2027-01-16"]["time"] == "8pm"
    assert by_date["2027-01-30"]["time"] == "6:30pm"
    assert by_date["2027-01-30"]["act"] == "ANOTHER NITE OUTSIDE OLD TOWN PART DOS"
    assert "George Devore" in by_date["2027-01-30"]["description"]
    assert by_date["2027-02-06"]["act"] == "Desert Highway"
    assert by_date["2027-02-06"]["time"] == ""
    assert "Eagles tribute" in by_date["2027-02-06"]["description"]
    assert len(merged) == 15

    bare = scraper.parse_josabis_homepage(
        """
        <html><body>
        <p>Josabi's</p>
        <p>POP PUNK NIGHT</p>
        <p>SAT JAN 9 AT 7 PM</p>
        </body></html>
        """,
        today=TODAY,
    )
    filled = scraper.merge_josabis(bare, seed, today=TODAY)
    jan9 = next(row for row in filled if row["date"] == "2027-01-09")
    assert jan9["act"] == "POP PUNK NIGHT"
    assert jan9["time"] == "7pm"
    assert jan9["ticket"] == "https://www.josabis.com"
    assert "Anthem 182" in jan9["description"]
    assert "Take This To Our Grave" in jan9["description"]


def test_josabis_seed_never_guesses_times_even_if_file_lists_one():
    rows = scraper.load_josabis_seed(today=TODAY)
    assert all(not row["time"] for row in rows)
    merged = scraper.scrape_josabis(today=TODAY, html=_homepage())
    seed_only = [row for row in merged if row["date"] not in {"2027-01-09", "2027-01-16", "2027-01-30"}]
    assert seed_only
    assert all(row["time"] == "" for row in seed_only)


def test_josabis_jan30_is_excluded_from_spotlight_concerts_are_eligible():
    merged = scraper.scrape_josabis(today=TODAY, html=_homepage())
    by_date = {row["date"]: row for row in merged}
    concert = dict(by_date["2027-01-09"], slug="josabis-pop-punk")
    comedy = dict(by_date["2027-01-30"], slug="josabis-old-town")
    assert concert["category"] == "Music"
    assert not catalog._is_spotlight_filler(concert)
    assert catalog._is_spotlight_filler(comedy)

    today = dt.date(2027, 1, 8)
    upcoming = [
        dict(concert, date="2027-01-09"),
        dict(comedy, date="2027-01-09"),
        {
            "slug": "floores",
            "date": "2027-01-09",
            "act": "Cody Canada",
            "venue": "John T. Floore's Country Store",
            "area": "Helotes",
            "group": "Helotes",
            "category": "Music",
            "ticket": "https://example.com/cody",
        },
        {
            "slug": "gruene",
            "date": "2027-01-09",
            "act": "Pat Green",
            "venue": "Gruene Hall",
            "area": "Gruene",
            "group": "Gruene / New Braunfels",
            "category": "Music",
            "ticket": "https://example.com/pat",
        },
    ]
    picks = catalog.weekend_spotlight(upcoming, [], today=today, limit=3)
    slugs = [event["slug"] for event in picks]
    assert "josabis-old-town" not in slugs
    assert "josabis-pop-punk" in slugs


def test_josabis_venue_registry_helotes_directory(client):
    place = store.venue_record(VENUE)
    assert place["town"] == "Helotes"
    assert place["address"] == "17200 TX-16 N, Helotes, TX 78023"
    assert place["website"] == "https://www.josabis.com"
    assert place["google_maps"].startswith("https://www.google.com/maps/search/")
    html = unescape(client.get("/venues").text)
    helotes = html.split('id="helotes"', 1)[1].split("</section>", 1)[0]
    assert "Josabi's" in helotes
    assert "17200 TX-16 N, Helotes, TX 78023" in helotes
    assert "https://www.josabis.com" in helotes
    assert "Google Maps" in helotes
    blocks = []
    marker = 'application/ld+json">'
    rest = client.get("/venues").text
    while marker in rest:
        rest = rest.split(marker, 1)[1]
        raw, rest = rest.split("</script>", 1)
        blocks.append(json.loads(raw))
    item_list = next(block for block in blocks if block.get("@type") == "ItemList")
    names = [entry["item"]["name"] for entry in item_list["itemListElement"]]
    assert "Josabi's" in names
    josabi = next(entry["item"] for entry in item_list["itemListElement"] if entry["item"]["name"] == "Josabi's")
    assert josabi["address"]["streetAddress"] == "17200 TX-16 N"
    assert josabi["address"]["addressLocality"] == "Helotes"


def test_josabis_fail_soft_keeps_last_good_rows():
    prev = {
        VENUE: [{
            "date": "2027-01-09",
            "venue": VENUE,
            "act": "Cached Pop Punk Night",
            "area": "Helotes",
            "category": "Music",
            "time": "8pm",
            "ticket": "https://www.josabis.com",
            "source": "https://www.josabis.com/",
            "price": "",
            "description": "Anthem 182",
        }]
    }
    rows, health = scraper.run_job(
        [VENUE],
        lambda: (_ for _ in ()).throw(RuntimeError("403")),
        prev,
        {VENUE: {"last_ok": "2026-12-28T06:00:00-06:00"}},
        "2026-12-29",
        "2027-02-17",
        "2026-12-29T07:00:00-06:00",
    )
    assert health[VENUE]["status"] == "fallback"
    assert rows[0]["act"] == "Cached Pop Punk Night"
