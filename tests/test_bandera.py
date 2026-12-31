import json
import pathlib
import datetime as dt
from html import unescape

import catalog
import db
import scraper
import seo
import store

FIX = pathlib.Path(__file__).parent / "fixtures"
BANDERA_TITLE = "Bandera TX Live Music & Events Calendar | Hill Country Beat"
BANDERA_DESCRIPTION = (
    "Live country music, honky-tonks, and weekend events in Bandera, TX — including "
    "11th Street Cowboy Bar and Flying L Ranch."
)
ELEVENTH = "11th Street Cowboy Bar"
FLYING_L = "Flying L Ranch Resort — Wild West Bar & Grill"


def _jsonld_blocks(html):
    blocks = []
    marker = 'application/ld+json">'
    rest = html
    while marker in rest:
        rest = rest.split(marker, 1)[1]
        raw, rest = rest.split("</script>", 1)
        blocks.append(json.loads(raw))
    return blocks


def _meta(html, name=None, prop=None):
    import re
    if name:
        match = re.search(rf'<meta name="{re.escape(name)}" content="([^"]*)"', html)
    else:
        match = re.search(rf'<meta property="{re.escape(prop)}" content="([^"]*)"', html)
    assert match, name or prop
    return unescape(match.group(1))


def _title(html):
    import re
    match = re.search(r"<title>(.*?)</title>", html)
    assert match
    return unescape(match.group(1))


def _canonical(html):
    import re
    match = re.search(r'<link rel="canonical" href="([^"]+)"', html)
    assert match
    return match.group(1)


def _insert_event(**fields):
    payload = {
        "slug": fields["slug"],
        "date": fields.get("date") or catalog.today_ct().isoformat(),
        "venue": fields.get("venue") or ELEVENTH,
        "area": fields.get("area") or "Bandera",
        "group_name": fields.get("group_name") or "Bandera",
        "category": fields.get("category") or "Music",
        "act": fields.get("act") or "Bandera Test Act",
        "time": fields.get("time") or "8pm",
        "ticket": fields.get("ticket") or "https://outhousetickets.com/events/example/tickets",
        "source": fields.get("source") or scraper.ELEVENTH_STREET_URL,
        "price": fields.get("price") or "Ticketed",
        "description": fields.get("description") or "Bandera fixture",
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


def test_bandera_route_seo_jsonld_and_filtering(client, monkeypatch):
    monkeypatch.setenv("SITE_URL", "https://hillcountrybeat.com")
    bandera = _insert_event(slug="bandera-junior-brown", act="Junior Brown", venue=ELEVENTH)
    other = _insert_event(
        slug="boerne-other-show",
        act="Boerne Other Show",
        venue="Free Roam Brewing Company",
        area="Boerne",
        group_name="Boerne",
        source="https://www.freeroambrewing.com/events",
        ticket="https://www.freeroambrewing.com/events",
        price="Free",
    )
    response = client.get("/bandera")
    assert response.status_code == 200
    html = response.text
    visible = unescape(html)
    page = seo.town_page("bandera")
    assert _title(html) == BANDERA_TITLE
    assert page["title"] == BANDERA_TITLE
    assert _meta(html, name="description") == BANDERA_DESCRIPTION
    assert _meta(html, prop="og:description") == BANDERA_DESCRIPTION
    assert _canonical(html) == "https://hillcountrybeat.com/bandera"
    assert page["intro"] in visible
    assert "Cowboy Capital of the World" in page["intro"]
    assert "honky-tonk" in page["intro"].lower()
    assert "11th Street Cowboy Bar" in page["intro"]
    assert "Flying L Ranch" in page["intro"]
    blocks = _jsonld_blocks(html)
    assert any(block.get("@type") == "WebSite" for block in blocks)
    item_list = next(block for block in blocks if block.get("@type") == "ItemList")
    names = [item.get("name") for item in item_list["itemListElement"]]
    assert bandera["act"] in names
    assert other["act"] not in names
    assert bandera["act"] in visible
    assert other["act"] not in visible
    filtered = catalog.filter_events(store.upcoming_events(), town="bandera")
    assert {event["slug"] for event in filtered} == {bandera["slug"]}
    assert all(catalog.town_for(event) == "Bandera" for event in filtered)


def test_bandera_sitemap_llms_venues_and_event_backlinks(client):
    event = _insert_event(slug="bandera-event-page", act="Toman Bros.", venue=ELEVENTH)
    flying = _insert_event(
        slug="bandera-flying-l-show",
        act="LIVE MUSIC: RODNEY JOE SMITH",
        venue=FLYING_L,
        source=scraper.FLYING_L_CALENDAR,
        ticket="https://flyingl.com/event/live-music-rodney-joe-smith-6/",
        price="Free",
        time="6:30pm–9:30pm",
    )
    sitemap = client.get("/sitemap.xml")
    assert sitemap.status_code == 200
    assert "/bandera</loc>" in sitemap.text

    llms = client.get("/llms.txt")
    assert llms.status_code == 200
    assert "/bandera" in llms.text
    assert "Bandera" in llms.text

    venues = client.get("/venues")
    assert venues.status_code == 200
    html = venues.text
    visible = unescape(html)
    assert ELEVENTH in visible
    assert FLYING_L in visible
    assert "307 11th St, Bandera, TX 78003" in visible
    assert "566 Flying L Drive, Bandera, TX 78003" in visible
    assert "https://11thstreetcowboybar.com/event-schedule/" in html
    assert "https://11thstreetcowboybar.com/\"" not in html
    blocks = _jsonld_blocks(html)
    item_list = next(block for block in blocks if block.get("@type") == "ItemList")
    by_name = {entry["item"]["name"]: entry["item"] for entry in item_list["itemListElement"]}
    for name, street, postal in (
        (ELEVENTH, "307 11th St", "78003"),
        (FLYING_L, "566 Flying L Drive", "78003"),
    ):
        item = by_name[name]
        raw_type = item["@type"]
        types = raw_type if isinstance(raw_type, list) else [raw_type]
        assert "MusicVenue" in types
        address = item["address"]
        assert address["@type"] == "PostalAddress"
        assert address["streetAddress"] == street
        assert address["addressLocality"] == "Bandera"
        assert address["addressRegion"] == "TX"
        assert address["postalCode"] == postal
        assert "Bandera, TX 78003" in store.venue_record(name)["address"]

    page = client.get(f"/event/{event['slug']}")
    assert page.status_code == 200
    assert 'href="/bandera"' in page.text
    assert "More in Bandera" in page.text
    music_ld = next(
        block for block in _jsonld_blocks(page.text) if block.get("@type") in {"MusicEvent", "Event"}
    )
    assert music_ld["location"]["@type"] == "MusicVenue"
    address = music_ld["location"]["address"]
    assert address["streetAddress"] == "307 11th St"
    assert address["addressLocality"] == "Bandera"
    assert address["postalCode"] == "78003"

    flying_page = client.get(f"/event/{flying['slug']}")
    flying_ld = next(
        block for block in _jsonld_blocks(flying_page.text) if block.get("@type") in {"MusicEvent", "Event"}
    )
    assert flying_ld["location"]["address"]["streetAddress"] == "566 Flying L Drive"
    assert flying_ld["location"]["address"]["postalCode"] == "78003"
    assert 'href="/bandera"' in flying_page.text


def test_bandera_town_for_and_slug_routing():
    assert catalog.TOWN_SLUGS["bandera"] == "Bandera"
    assert ("Bandera", "Bandera") in catalog.TOWNS
    event = {"area": "Bandera", "group": "Bandera", "venue": ELEVENTH}
    assert catalog.town_for(event) == "Bandera"
    assert catalog.city_for(event) == "Bandera"
    assert catalog.town_slug("Bandera") == "bandera"
    assert seo.landing_slug_for(event) == "bandera"
    grouped = {"area": "Bandera", "group_name": "", "venue": FLYING_L}
    assert catalog.town_for(grouped) == "Bandera"
    filtered = catalog.filter_events(
        [
            {"date": catalog.today_ct().isoformat(), "act": "Junior Brown", "venue": ELEVENTH,
             "area": "Bandera", "group": "Bandera", "category": "Music", "price": "Ticketed"},
            {"date": catalog.today_ct().isoformat(), "act": "Boerne Show", "venue": "Free Roam Brewing Company",
             "area": "Boerne", "group": "Boerne", "category": "Music", "price": "Free"},
        ],
        town="bandera",
        today=catalog.today_ct(),
    )
    assert [row["act"] for row in filtered] == ["Junior Brown"]
    assert scraper.AREA_GROUP["Bandera"] == "Bandera"
    assert seo.town_page("bandera")["group"] == "Bandera"


def test_11th_street_parser_reads_schedule_fixture_and_skips_applications():
    html = (FIX / "11th_street_event_schedule.html").read_text(encoding="utf-8")
    rows = scraper.parse_11th_street(html)
    titles = [row["act"] for row in rows]
    assert "Junior Brown" in titles
    assert "Toman Bros. 45th Anniversary Celebration" in titles
    assert "Cowboy Mardi Gras" in titles
    assert "Cowboy Mardi Gras Parade Application" not in titles
    by_act = {}
    for row in rows:
        by_act.setdefault(row["act"], []).append(row)
    junior = by_act["Junior Brown"][0]
    assert junior["date"] == "2026-12-31"
    assert junior["venue"] == ELEVENTH
    assert junior["area"] == "Bandera"
    assert junior["category"] == "Music"
    assert junior["ticket"] == "https://outhousetickets.com/events/11th-street-cowboy-bar-junior-brown-123126/tickets"
    assert junior["source"] == "https://11thstreetcowboybar.com/event-schedule/"
    toman = by_act["Toman Bros. 45th Anniversary Celebration"][0]
    assert toman["date"] == "2027-01-02"
    assert toman["ticket"].startswith("https://outhousetickets.com/events/11th-street-toman-bros-010227/tickets")
    mardi = by_act["Cowboy Mardi Gras"]
    assert [row["date"] for row in mardi] == ["2027-01-28", "2027-01-29", "2027-01-30"]
    assert all(row["category"] == "Festival/Market" for row in mardi)
    assert all(row["ticket"] == "https://outhousetickets.com/events/cowboy-mardi-gras-2027/tickets" for row in mardi)
    assert all("wildapricot.org" not in (row["ticket"] or "") for row in rows)
    assert scraper.ELEVENTH_STREET_URL == "https://11thstreetcowboybar.com/event-schedule/"
    assert scraper.ELEVENTH_STREET_URL.rstrip("/") != "https://11thstreetcowboybar.com"
    source = pathlib.Path(scraper.__file__).read_text(encoding="utf-8")
    assert "https://11thstreetcowboybar.com/event-schedule/" in source
    assert 'fetch_text("https://11thstreetcowboybar.com/"' not in source
    assert "https://11thstreetcowboybar.com/\"" not in source.replace(
        "https://11thstreetcowboybar.com/event-schedule/", ""
    )


def test_11th_street_challenge_page_is_detected():
    challenge = (
        "<html><head><title>One moment, please...</title></head>"
        "<body>Please wait while your request is being verified...</body></html>"
    )
    assert scraper.looks_like_challenge(200, challenge)
    assert not scraper._eleventh_street_html_ok(challenge)
    html = (FIX / "11th_street_event_schedule.html").read_text(encoding="utf-8")
    assert scraper._eleventh_street_html_ok(html)


def test_11th_street_scraper_never_fetches_homepage(monkeypatch):
    html = (FIX / "11th_street_event_schedule.html").read_text(encoding="utf-8")
    fetched = []

    def fake_fetch(url, **_kw):
        fetched.append(url)
        if url.rstrip("/") == "https://11thstreetcowboybar.com":
            raise AssertionError("scraper fetched the bare 11th Street homepage")
        return html

    monkeypatch.setattr(scraper, "fetch_text", fake_fetch)
    rows = scraper.scrape_11th_street()
    assert fetched[0] == "https://11thstreetcowboybar.com/event-schedule/"
    assert "https://11thstreetcowboybar.com" not in fetched
    assert rows
    assert all(row["source"] == scraper.ELEVENTH_STREET_URL for row in rows)


def test_flying_l_tribe_parser_reads_friday_shows_and_skips_placeholders():
    payload = json.loads((FIX / "flying_l_tribe.json").read_text(encoding="utf-8"))
    rows = scraper.parse_flying_l_tribe(payload, today=dt.date(2026, 12, 28))
    titles = [row["act"] for row in rows]
    assert "NO LIVE MUSIC TONIGHT-HAPPY NEW YEAR!" not in titles
    assert all(not title.lower().startswith("no live music tonight") for title in titles)
    assert titles == [
        "LIVE MUSIC: RODNEY JOE SMITH",
        "LIVE MUSIC with Bob Stewart",
        "LIVE MUSIC: RANDY & WILLIE",
        "LIVE MUSIC with Wade Lowrie",
    ]
    first = rows[0]
    assert first["date"] == "2027-01-08"
    assert first["time"] == "6:30pm–9:30pm"
    assert first["price"] == "Free"
    assert first["category"] == "Music"
    assert first["venue"] == FLYING_L
    assert first["area"] == "Bandera"
    assert first["ticket"] == "https://flyingl.com/event/live-music-rodney-joe-smith-6/"
    assert first["source"] == scraper.FLYING_L_CALENDAR
    wade = next(row for row in rows if row["act"] == "LIVE MUSIC with Wade Lowrie")
    assert wade["date"] == "2027-02-26"
    assert wade["price"] == "Free"
    assert wade["time"] == "6:30pm–9:30pm"


def test_flying_l_scraper_paginates_and_sends_browser_user_agent(monkeypatch):
    page1 = {
        "events": [
            {
                "title": "NO LIVE MUSIC TONIGHT-HAPPY NEW YEAR!",
                "start_date": "2027-01-01 08:00:00",
                "end_date": "2027-01-01 17:00:00",
                "url": "https://flyingl.com/event/no-live-music-tonight-happy-new-year/",
                "cost": "",
                "categories": [],
                "description": "",
            },
            {
                "title": "LIVE MUSIC: RODNEY JOE SMITH",
                "start_date": "2027-01-08 18:30:00",
                "end_date": "2027-01-08 21:30:00",
                "url": "https://flyingl.com/event/live-music-rodney-joe-smith-6/",
                "cost": "",
                "categories": [{"name": "LIVE MUSIC"}],
                "description": "<p>* No Cover Charge</p>",
            },
        ],
        "next_rest_url": "https://flyingl.com/wp-json/tribe/events/v1/events?page=2",
    }
    page2 = {
        "events": [
            {
                "title": "LIVE MUSIC with Bob Stewart",
                "start_date": "2027-01-15 18:30:00",
                "end_date": "2027-01-15 21:30:00",
                "url": "https://flyingl.com/event/live-music-with-bob-stewart-7/",
                "cost": "",
                "categories": [{"name": "LIVE MUSIC"}],
                "description": "<p>* No Cover Charge</p>",
            }
        ],
        "next_rest_url": None,
    }
    calls = []

    class FakeResponse:
        def __init__(self, payload):
            self._payload = payload

        def json(self):
            return self._payload

    def getter(url, **_kw):
        calls.append(url)
        if "page=2" in url:
            return FakeResponse(page2)
        return FakeResponse(page1)

    rows = scraper.scrape_flying_l(today=dt.date(2026, 12, 28), getter=getter)
    assert [row["act"] for row in rows] == [
        "LIVE MUSIC: RODNEY JOE SMITH",
        "LIVE MUSIC with Bob Stewart",
    ]
    assert calls[0].startswith(scraper.FLYING_L_REST)
    assert "per_page=50" in calls[0]
    assert calls[1] == page1["next_rest_url"]

    captured = {}

    class FakeRequestsResponse:
        status_code = 200
        text = '{"events":[]}'

        def json(self):
            return {"events": []}

    def fake_get(url, timeout=30, headers=None):
        captured["url"] = url
        captured["headers"] = headers or {}
        return FakeRequestsResponse()

    import requests
    monkeypatch.setattr(requests, "get", fake_get)
    scraper.fetch_flying_l_response(scraper.FLYING_L_REST)
    assert "Mozilla/5.0" in captured["headers"]["User-Agent"]
    assert "Chrome/" in captured["headers"]["User-Agent"]
