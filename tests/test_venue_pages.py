import datetime as dt
import json
import pathlib
import re
from html import unescape
from xml.etree import ElementTree

import catalog
import db
import pagecache
import seo
import store
import venues

FIRST_WAVE = [
    ("Gruene Hall", "gruene-hall", "Gruene Hall is at 1281 Gruene Rd, New Braunfels, TX 78130, in Gruene."),
    ("Luckenbach Texas", "luckenbach-texas", "Luckenbach Texas is at 412 Luckenbach Town Loop, Fredericksburg, TX 78624, in Luckenbach."),
    ("11th Street Cowboy Bar", "11th-street-cowboy-bar", "11th Street Cowboy Bar is at 307 11th St, Bandera, TX 78003."),
    ("Crossroads Saloon", "crossroads-saloon", "Crossroads Saloon is at 305 W Main St, Fredericksburg, TX 78624."),
    ("The Pearl", "the-pearl", "The Pearl is at 303 Pearl Pkwy, San Antonio, TX 78215."),
    ("Singing Water Vineyards", "singing-water-vineyards", "Singing Water Vineyards is at 316 Mill Dam Rd, Comfort, TX 78013."),
    ("Sam's Burger Joint", "sams-burger-joint", "Sam's Burger Joint is at 330 E Grayson St, San Antonio, TX 78215."),
    ("Krause's Cafe", "krauses-cafe", "Krause's Cafe is at 148 S Castell Ave, New Braunfels, TX 78130."),
    ("The Dodging Duck Brewhaus", "the-dodging-duck-brewhaus", "The Dodging Duck Brewhaus is at 402 River Rd, Boerne, TX 78006."),
    ("Hondo's on Main", "hondos-on-main", "Hondo's on Main is at 312 W Main St, Fredericksburg, TX 78624."),
    ("Free Roam Brewing Company", "free-roam-brewing-company", "Free Roam Brewing Company is at 325 S Main St, Boerne, TX 78006."),
]

AI_TELLS = (
    "delve", "crucial", "pivotal", "tapestry", "seamless", "realm", "landscape",
    "navigate", "nuanced", "robust", "ecosystem", "holistic", "moreover",
    "furthermore", "that said", "here's the thing", "most people",
    "after careful consideration", "to provide a quick update",
)


def _jsonld_blocks(html):
    blocks = []
    marker = 'application/ld+json">'
    rest = html
    while marker in rest:
        rest = rest.split(marker, 1)[1]
        raw, rest = rest.split("</script>", 1)
        blocks.append(json.loads(raw))
    return blocks


def _title(html):
    match = re.search(r"<title>(.*?)</title>", html)
    assert match
    return unescape(match.group(1))


def _meta(html, name=None, prop=None):
    if name:
        match = re.search(rf'<meta name="{re.escape(name)}" content="([^"]*)"', html)
    else:
        match = re.search(rf'<meta property="{re.escape(prop)}" content="([^"]*)"', html)
    assert match, name or prop
    return unescape(match.group(1))


def _canonical(html):
    match = re.search(r'<link rel="canonical" href="([^"]+)"', html)
    assert match
    return match.group(1)


def _insert_event(**fields):
    payload = {
        "slug": fields["slug"],
        "date": fields.get("date") or catalog.today_ct().isoformat(),
        "venue": fields.get("venue") or "Gruene Hall",
        "area": fields.get("area") or "Gruene",
        "group_name": fields.get("group_name") or "Gruene / New Braunfels",
        "category": fields.get("category") or "Music",
        "act": fields.get("act") or "Venue Page Act",
        "time": fields.get("time") if "time" in fields else "8pm",
        "ticket": fields.get("ticket") or "https://example.com/tickets",
        "source": fields.get("source") or "https://example.com/calendar",
        "price": fields.get("price") if "price" in fields else "$20",
        "description": fields.get("description") or "Venue fixture",
        "status": fields.get("status") or "live",
    }
    db.execute(
        """INSERT INTO events(slug, date, venue, area, group_name, category, act, time, ticket, source,
           price, description, origin, status, featured, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?, 'scrape', ?, 0, ?)""",
        (
            payload["slug"], payload["date"], payload["venue"], payload["area"], payload["group_name"],
            payload["category"], payload["act"], payload["time"], payload["ticket"], payload["source"],
            payload["price"], payload["description"], payload["status"], store.now_iso(),
        ),
    )
    event = store.event_by_slug(payload["slug"]) or db.query_one(
        "SELECT * FROM events WHERE slug = ?", (payload["slug"],)
    )
    if event:
        store.register_event_slug(event if isinstance(event, dict) else dict(event))
    return payload


def _write_webp(path: pathlib.Path, size=(1600, 900), color=(36, 66, 52)):
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path, "WEBP", quality=70)


def test_acceptance_1_priority_pages_have_unique_seo(client):
    titles = []
    descriptions = []
    year = catalog.today_ct().year
    for name, slug, intro in FIRST_WAVE:
        response = client.get(f"/venues/{slug}")
        assert response.status_code == 200, slug
        html = response.text
        visible = unescape(html)
        assert html.count("<h1>") == 1
        assert f"<h1>{name} Schedule and Upcoming Shows</h1>" in visible
        title = _title(html)
        description = _meta(html, name="description")
        titles.append(title)
        descriptions.append(description)
        expected_title = venues.page_title(name, year=year)
        assert title == expected_title, (slug, title, expected_title)
        upcoming = venues.upcoming_for_venue(name)
        assert description == venues.meta_description(name, empty=not upcoming)
        assert intro in visible
        assert _canonical(html) == f"http://testserver/venues/{slug}"
        assert _meta(html, prop="og:title") == title
        assert _meta(html, prop="og:description") == description
        assert _meta(html, prop="og:url") == f"http://testserver/venues/{slug}"
        assert 'content="index,follow"' in html
    assert len(FIRST_WAVE) == 11
    assert len(venues.FIRST_WAVE) == 11
    assert len(set(titles)) == 11
    assert len(set(descriptions)) == 11


def test_acceptance_2_legacy_urls_301_once(client):
    cases = [
        ("/venue/gruene-hall", "/venues/gruene-hall"),
        ("/venues/gruene-hall/", "/venues/gruene-hall"),
        ("/?q=Gruene%20Hall", "/venues/gruene-hall"),
        ("/?q=gruene+hall", "/venues/gruene-hall"),
        ("/venues/sam-s-burger-joint", "/venues/sams-burger-joint"),
        ("/venue/gruene-hall/", "/venues/gruene-hall"),
        ("/venues/krause-s-cafe", "/venues/krauses-cafe"),
        ("/venues/hondo-s-on-main", "/venues/hondos-on-main"),
        ("/venues/luckenbach", "/venues/luckenbach-texas"),
    ]
    for source, target in cases:
        response = client.get(source, follow_redirects=False)
        assert response.status_code == 301, source
        location = response.headers["location"]
        assert location.split("?")[0] == target, (source, location)
        landed = client.get(location, follow_redirects=False)
        assert landed.status_code == 200, (source, location, landed.status_code)


def test_acceptance_3_luckenbach_merged_and_towns_link_venues(client):
    redirected = client.get("/luckenbach", follow_redirects=False)
    assert redirected.status_code == 301
    assert redirected.headers["location"].split("?")[0] == "/venues/luckenbach-texas"
    paged = client.get("/luckenbach?page=2", follow_redirects=False)
    assert paged.status_code == 301
    expected_page = venues.redirect_search_path("Luckenbach Texas", page=2)
    assert paged.headers["location"].split("?")[0] == expected_page
    sitemap = client.get("/sitemap.xml").text
    assert "/luckenbach</loc>" not in sitemap
    gruene = client.get("/gruene")
    nb = client.get("/new-braunfels")
    assert gruene.status_code == 200
    assert nb.status_code == 200
    assert "Venues in Gruene" in gruene.text
    assert 'href="/venues/gruene-hall"' in gruene.text
    assert 'href="/venues/krauses-cafe"' in gruene.text
    assert gruene.text.index("Gruene Hall") < gruene.text.index("Krause")
    assert 'href="/venues/krauses-cafe"' in nb.text
    assert seo.town_page("gruene")["title"] == "Gruene TX Live Music & Events | Hill Country Beat"


def test_acceptance_4_unknown_disabled_and_general_search(client):
    unknown = client.get("/venues/not-a-real-venue")
    assert unknown.status_code == 404
    disabled = client.get("/venues/tapatio-springs-resort")
    assert disabled.status_code == 404
    directory = client.get("/venues").text
    assert 'href="/?q=Tapatio%20Springs%20Resort"' in directory or 'href="/?q=Tapatio Springs Resort"' in directory
    assert 'href="/venues/free-roam-brewing-company"' in directory
    blues = client.get("/?q=blues")
    assert blues.status_code == 200
    combined = client.get("/?q=Gruene%20Hall&when=weekend")
    assert combined.status_code == 200
    assert 'href="/venues/gruene-hall"' in combined.text
    town_search = client.get("/?q=Gruene%20Hall&town=gruene")
    assert town_search.status_code == 200


def test_free_roam_page_matches_alias_events(client):
    page = client.get("/venues/free-roam-brewing-company")
    assert page.status_code == 200
    html = page.text
    assert "Free Roam Brewing Company is at 325 S Main St, Boerne, TX 78006." in unescape(html)
    assert "venue-hero" not in html
    assert "/static/og-image.jpg" in html
    graph = next(block for block in _jsonld_blocks(html) if "@graph" in block)
    assert graph["@graph"][0]["@type"] == "MusicVenue"
    assert graph["@graph"][0]["@id"].endswith("/venues/free-roam-brewing-company#venue")
    assert "/venues/free-roam-brewing-company</loc>" in client.get("/sitemap.xml").text
    assert 'href="/venues/free-roam-brewing-company"' in client.get("/").text
    assert 'href="/venues/free-roam-brewing-company"' in client.get("/boerne").text

    alias = _insert_event(
        slug="free-roam-alias-show",
        act="Alias Night",
        venue="Free Roam Brewing",
        area="Boerne",
        group_name="Boerne",
    )
    co = _insert_event(
        slug="free-roam-co-show",
        act="Co Night",
        venue="Free Roam Brewing Co.",
        area="Boerne",
        group_name="Boerne",
    )
    visible = unescape(client.get("/venues/free-roam-brewing-company").text)
    assert alias["act"] in visible
    assert co["act"] in visible
    event_page = client.get("/event/" + alias["slug"]).text
    assert 'href="/venues/free-roam-brewing-company"' in event_page
    redirected = client.get("/?q=Free%20Roam%20Brewing", follow_redirects=False)
    assert redirected.status_code == 301
    assert redirected.headers["location"].split("?")[0] == "/venues/free-roam-brewing-company"


def test_acceptance_5_exact_venue_match_only(client):
    own = _insert_event(slug="exact-gruene-own", act="Hall Headliner", venue="Gruene Hall")
    other = _insert_event(
        slug="exact-other-mentions-hall",
        act="Porch Night",
        venue="Krause's Cafe",
        area="New Braunfels",
        description="A tribute night that mentions Gruene Hall in the notes.",
    )
    html = unescape(client.get("/venues/gruene-hall").text)
    assert own["act"] in html
    assert other["act"] not in html
    krause = unescape(client.get("/venues/krauses-cafe").text)
    assert other["act"] in krause


def test_acceptance_6_dates_times_prices_and_order(client):
    day = catalog.today_ct().isoformat()
    later = _insert_event(slug="order-late", act="Late Set", time="10pm", price="$25", date=day)
    early = _insert_event(slug="order-early", act="Early Set", time="6pm", price="Free", date=day)
    tba = _insert_event(slug="order-tba", act="Time Unknown", time="", price="", date=day)
    html = unescape(client.get("/venues/gruene-hall").text)
    assert html.index("Early Set") < html.index("Late Set") < html.index("Time Unknown")
    assert "Time TBA" in html
    assert "Price not listed" in html
    assert "Free" in html
    assert later["act"] and early["act"] and tba["act"]
    pretty = catalog.format_pretty_date(day)
    assert pretty in html


def test_acceptance_7_pagination_covers_every_event_once(client):
    today = catalog.today_ct()
    for venue, slug, area, group in (
        ("Gruene Hall", "gruene-hall", "Gruene", "Gruene / New Braunfels"),
        ("Luckenbach Texas", "luckenbach-texas", "Luckenbach", "Luckenbach"),
    ):
        db.execute("DELETE FROM events WHERE venue = ?", (venue,))
        for index in range(65):
            day = (today + dt.timedelta(days=index // 3)).isoformat()
            _insert_event(
                slug=f"{slug}-page-{index:02d}",
                act=f"{venue} Page Act {index:02d}",
                venue=venue,
                area=area,
                group_name=group,
                date=day,
                time="7pm" if index % 2 == 0 else "9pm",
            )
        first = client.get(f"/venues/{slug}")
        assert first.status_code == 200
        assert 'href="/venues/%s/page/2"' % slug in first.text
        page1 = client.get(f"/venues/{slug}/page/1", follow_redirects=False)
        assert page1.status_code == 301
        assert page1.headers["location"].split("?")[0] == f"/venues/{slug}"
        missing = client.get(f"/venues/{slug}/page/9")
        assert missing.status_code == 404
        invalid = client.get(f"/venues/{slug}/page/nope")
        assert invalid.status_code == 404
        second = client.get(f"/venues/{slug}/page/2")
        assert second.status_code == 200
        assert _canonical(second.text) == f"http://testserver/venues/{slug}/page/2"
        title = _title(second.text)
        assert " | Page 2" in title
        assert title.index("Schedule") < title.index("Page 2")
        assert title.index("Page 2") < title.index("Hill Country Beat")
        page1_description = _meta(first.text, name="description")
        page2_description = _meta(second.text, name="description")
        assert page2_description != page1_description
        assert "Page 2" in page2_description
        assert _meta(second.text, prop="og:description") == page2_description
        assert "Page 2" not in page1_description
        assert f"{venue} Schedule and Upcoming Shows" in second.text
        found = []
        for page in (first.text, second.text):
            upcoming_html = page.split('id="upcoming-shows"', 1)[1]
            found.extend(re.findall(rf"/event/{re.escape(slug)}-page-\d+", upcoming_html))
        assert len(found) == 65
        assert len(set(found)) == 65


def test_acceptance_8_weekend_window_and_filler(client, monkeypatch):
    monday = dt.date(2026, 12, 28)
    friday = dt.date(2027, 1, 1)
    saturday = dt.date(2027, 1, 2)
    sunday = dt.date(2027, 1, 3)
    nye_thursday = dt.date(2026, 12, 31)

    def freeze(day):
        monkeypatch.setattr(catalog, "today_ct", lambda: day)

    freeze(monday)
    assert venues.venue_weekend_bounds(monday) == (friday, sunday)
    freeze(friday)
    assert venues.venue_weekend_bounds(friday) == (friday, sunday)
    freeze(saturday)
    assert venues.venue_weekend_bounds(saturday) == (saturday, sunday)
    freeze(sunday)
    assert venues.venue_weekend_bounds(sunday) == (sunday, sunday)
    freeze(nye_thursday)
    start, end = venues.venue_weekend_bounds(nye_thursday)
    assert start == friday and end == sunday

    freeze(friday)
    db.execute("DELETE FROM events WHERE venue = ?", ("Gruene Hall",))
    _insert_event(slug="wk-fri", act="Friday Dance", date=friday.isoformat(), time="8pm")
    _insert_event(slug="wk-sat", act="Saturday Dance", date=saturday.isoformat(), time="8pm")
    _insert_event(slug="wk-sun", act="Sunday Dance", date=sunday.isoformat(), time="4pm")
    _insert_event(slug="wk-watch", act="NFL Watch Party", date=saturday.isoformat(), time="3pm")
    _insert_event(slug="wk-darts", act="Dart Tournament", date=friday.isoformat(), time="7pm")
    _insert_event(slug="wk-poker", act="Texas Hold Em Night", date=sunday.isoformat(), time="6pm")
    html = unescape(client.get("/venues/gruene-hall").text)
    weekend = html.split("This weekend at Gruene Hall", 1)[1].split("Upcoming shows at Gruene Hall", 1)[0]
    assert "Friday Dance" in weekend
    assert "Saturday Dance" in weekend
    assert "Sunday Dance" in weekend
    assert "NFL Watch Party" not in weekend
    assert "Dart Tournament" not in weekend
    assert "Texas Hold Em Night" not in weekend
    full = html.split("Upcoming shows at Gruene Hall", 1)[1]
    assert "NFL Watch Party" in full
    assert "Dart Tournament" in full

    freeze(monday)
    html = unescape(client.get("/venues/gruene-hall").text)
    weekend = html.split("This weekend at Gruene Hall", 1)[1].split("Upcoming shows at Gruene Hall", 1)[0]
    assert "Friday Dance" in weekend


def test_acceptance_9_past_events_and_ended_pages(client):
    yesterday = (catalog.today_ct() - dt.timedelta(days=1)).isoformat()
    past = _insert_event(
        slug="past-gruene-yesterday",
        act="Yesterday Hall Show",
        date=yesterday,
        status="ended",
    )
    upcoming = _insert_event(slug="future-gruene-show", act="Tomorrow Hall Show")
    html = unescape(client.get("/venues/gruene-hall").text)
    upcoming_html = html.split("Upcoming shows at Gruene Hall", 1)[-1]
    assert "Yesterday Hall Show" not in upcoming_html.split("Recent past shows", 1)[0]
    assert "Recent past shows" in html
    assert "Yesterday Hall Show" in html
    graph = next(block for block in _jsonld_blocks(client.get("/venues/gruene-hall").text) if "@graph" in block)
    dumped = json.dumps(graph)
    assert "Yesterday Hall Show" not in dumped
    assert upcoming["act"] in dumped or upcoming["slug"] in dumped

    old = _insert_event(
        slug="ended-forty-venue",
        act="Forty Day Venue Show",
        date=(catalog.today_ct() - dt.timedelta(days=40)).isoformat(),
        status="ended",
    )
    page = client.get("/event/" + old["slug"])
    assert page.status_code == 200
    assert 'name="robots" content="noindex,follow"' in page.text
    assert 'href="/venues/gruene-hall"' in page.text

    store.record_slug(
        "old-venue-event-slug",
        event_id=store.event_by_slug(upcoming["slug"])["id"],
        canonical_slug=upcoming["slug"],
        redirect_to="/event/" + upcoming["slug"],
        venue="Gruene Hall",
    )
    redirected = client.get("/event/old-venue-event-slug", follow_redirects=False)
    assert redirected.status_code == 301
    assert redirected.headers["location"] == "/event/" + upcoming["slug"]
    assert past["act"]


def test_acceptance_10_empty_state_stays_indexable(client):
    db.execute("DELETE FROM events WHERE venue = ?", ("11th Street Cowboy Bar",))
    response = client.get("/venues/11th-street-cowboy-bar")
    assert response.status_code == 200
    html = response.text
    assert "No shows listed right now." in html
    assert 'content="index,follow"' in html
    assert "Nearby venues" in html
    assert "Know about a show? Submit an event." in html
    assert "/venues/11th-street-cowboy-bar</loc>" in client.get("/sitemap.xml").text
    graph = next(block for block in _jsonld_blocks(html) if "@graph" in block)
    types = [node.get("@type") for node in graph["@graph"]]
    assert "ItemList" not in types
    assert "MusicEvent" not in json.dumps(graph)
    assert "This weekend at" not in html
    assert "Upcoming shows at" not in html


def test_acceptance_11_jsonld_matches_visible_content(client):
    _insert_event(slug="jsonld-gruene-show", act="Graph Headliner", price="", time="")
    for path in ("/venues/gruene-hall", "/venues/11th-street-cowboy-bar"):
        html = client.get(path).text
        blocks = _jsonld_blocks(html)
        graph = next(block for block in blocks if "@graph" in block)
        venue_node = graph["@graph"][0]
        crumbs = next(node for node in graph["@graph"] if node.get("@type") == "BreadcrumbList")
        assert venue_node["name"] in unescape(html)
        assert venue_node["@id"].endswith("#venue")
        assert crumbs["itemListElement"][0]["name"] == "Home"
        if path.endswith("gruene-hall"):
            assert venue_node["@type"] == "MusicVenue"
            item_list = next(node for node in graph["@graph"] if node.get("@type") == "ItemList")
            urls = [entry["item"]["url"] for entry in item_list["itemListElement"]]
            assert len(urls) == len(set(urls))
            event = next(entry["item"] for entry in item_list["itemListElement"] if entry["item"]["name"] == "Graph Headliner")
            assert event["startDate"] == catalog.today_ct().isoformat()
            assert "endDate" not in event
            assert event["location"]["@id"] == venue_node["@id"]
            assert "price" not in event.get("offers", {})
            assert event["url"].endswith("/event/jsonld-gruene-show")
        else:
            pearl = _jsonld_blocks(client.get("/venues/the-pearl").text)
            pearl_graph = next(block for block in pearl if "@graph" in block)
            assert pearl_graph["@graph"][0]["@type"] == "Place"

    # Local schema checks stand in for Schema Markup Validator / Rich Results.
    sample = client.get("/venues/gruene-hall").text
    graph = next(block for block in _jsonld_blocks(sample) if "@graph" in block)
    for node in graph["@graph"]:
        assert node.get("@type")
    weekend_names = re.findall(r'This weekend at Gruene Hall.*?</section>', sample, re.S)
    assert weekend_names


def test_acceptance_12_internal_links_across_site(client):
    upcoming = _insert_event(slug="link-gruene-live", act="Linked Hall Show")
    ended = _insert_event(
        slug="link-gruene-ended",
        act="Ended Hall Show",
        date=(catalog.today_ct() - dt.timedelta(days=2)).isoformat(),
        status="ended",
    )
    directory = client.get("/venues").text
    home = client.get("/").text
    town = client.get("/gruene").text
    live = client.get("/event/" + upcoming["slug"]).text
    past = client.get("/event/" + ended["slug"]).text
    for name, slug, _intro in FIRST_WAVE:
        href = f"/venues/{slug}"
        assert href in directory, name
        assert href in home, name
    assert 'href="/venues/gruene-hall"' in town
    assert 'href="/venues/gruene-hall"' in live
    assert "See the Gruene Hall schedule" in live
    assert 'href="/venues/gruene-hall"' in past
    artist = None
    for row in store.upcoming_events():
        matched = __import__("artists").match_event(row)
        if matched:
            artist = matched[0]
            break
    if artist:
        page = client.get(artist["href"]).text
        assert "venue-pill" in page
    upcoming_page = client.get("/upcoming/page/2")
    if upcoming_page.status_code == 200:
        assert "venue-pill" in upcoming_page.text


def test_acceptance_13_sitemap_lastmod_is_per_venue(client):
    venues.sync_page_state()
    xml = client.get("/sitemap.xml").text
    ElementTree.fromstring(xml)
    for _name, slug, _intro in FIRST_WAVE:
        assert xml.count(f"/venues/{slug}</loc>") == 1
        assert f"/venues/{slug}/</loc>" not in xml
    stamps = {
        slug: re.search(rf"/venues/{slug}</loc><lastmod>([^<]+)</lastmod>", xml).group(1)
        for _name, slug, _intro in FIRST_WAVE
    }
    assert all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", stamp) for stamp in stamps.values())

    before = dict(stamps)
    venues.sync_page_state()
    unchanged = client.get("/sitemap.xml").text
    for _name, slug, _intro in FIRST_WAVE:
        stamp = re.search(rf"/venues/{slug}</loc><lastmod>([^<]+)</lastmod>", unchanged).group(1)
        assert stamp == before[slug]

    _insert_event(slug="lastmod-gruene-new", act="Lastmod Hall Show")
    venues.sync_page_state()
    changed = client.get("/sitemap.xml").text
    gruene_stamp = re.search(r"/venues/gruene-hall</loc><lastmod>([^<]+)</lastmod>", changed).group(1)
    krause_stamp = re.search(r"/venues/krauses-cafe</loc><lastmod>([^<]+)</lastmod>", changed).group(1)
    assert gruene_stamp == catalog.today_ct().isoformat()
    assert krause_stamp == before["krauses-cafe"]


def test_acceptance_14_utm_canonical_is_clean(client):
    html = client.get("/venues/gruene-hall?utm_source=test").text
    assert _canonical(html) == "http://testserver/venues/gruene-hall"
    assert "utm_source" not in _canonical(html)


def test_acceptance_15_photo_slots(client, tmp_path, monkeypatch):
    static = pathlib.Path(__file__).resolve().parents[1] / "static" / "venues"
    hero = static / "gruene-hall" / "hero.webp"
    gallery = static / "gruene-hall" / "01.webp"
    gallery_only = static / "sams-burger-joint" / "01.webp"
    _write_webp(hero, (1600, 900))
    _write_webp(gallery, (1200, 800), (180, 75, 43))
    _write_webp(gallery_only, (1200, 800), (90, 70, 40))
    monkeypatch.setitem(store.VENUE_META["Gruene Hall"], "photos", {
        "hero": {
            "src": "/static/venues/gruene-hall/hero.webp",
            "alt": "Gruene Hall dance floor and stage",
            "width": 1600,
            "height": 900,
            "credit": "Hill Country Beat",
            "rights": "hcb-owned",
        },
        "gallery": [{
            "src": "/static/venues/gruene-hall/01.webp",
            "alt": "Gruene Hall entrance",
            "width": 1200,
            "height": 800,
            "credit": "Gruene Hall",
            "rights": "venue-permission",
        }],
    })
    monkeypatch.setitem(store.VENUE_META["Sam's Burger Joint"], "photos", {
        "gallery": [{
            "src": "/static/venues/sams-burger-joint/01.webp",
            "alt": "Sam's Burger Joint stage",
            "width": 1200,
            "height": 800,
        }],
    })
    try:
        pictured = client.get("/venues/gruene-hall").text
        assert 'src="/static/venues/gruene-hall/hero.webp"' in pictured
        assert 'alt="Gruene Hall dance floor and stage"' in pictured
        assert 'width="1600"' in pictured and 'height="900"' in pictured
        assert 'loading="eager"' in pictured
        assert 'loading="lazy"' in pictured
        assert 'decoding="async"' in pictured
        assert _meta(pictured, prop="og:image").endswith("/static/venues/gruene-hall/hero.webp")
        assert _meta(pictured, prop="og:image:alt") == "Gruene Hall dance floor and stage"
        assert _meta(pictured, prop="og:image:type") == "image/webp"
        graph = next(block for block in _jsonld_blocks(pictured) if "@graph" in block)
        assert graph["@graph"][0]["image"].endswith("/static/venues/gruene-hall/hero.webp")

        gallery_html = client.get("/venues/sams-burger-joint").text
        assert "venue-hero" not in gallery_html
        assert 'src="/static/venues/sams-burger-joint/01.webp"' in gallery_html
        assert 'loading="lazy"' in gallery_html
        assert "/static/og-image.jpg" in gallery_html

        plain = client.get("/venues/hondos-on-main").text
        assert "venue-hero" not in plain
        assert "venue-gallery" not in plain
        assert "/static/og-image.jpg" in plain
        plain_graph = next(block for block in _jsonld_blocks(plain) if "@graph" in block)
        assert "image" not in plain_graph["@graph"][0]

        monkeypatch.setitem(store.VENUE_META["Krause's Cafe"], "photos", {
            "hero": {
                "src": "/static/venues/krauses-cafe/missing.webp",
                "alt": "Missing hall",
                "width": 1600,
                "height": 900,
            }
        })
        missing = client.get("/venues/krauses-cafe").text
        assert "venue-hero" not in missing
        assert "/static/og-image.jpg" in missing
    finally:
        for path in (hero, gallery, gallery_only):
            if path.exists():
                path.unlink()
        for folder in (hero.parent, gallery_only.parent):
            if folder.exists() and not any(folder.iterdir()):
                folder.rmdir()


def test_acceptance_16_cache_invalidation_and_existing_suites(client, monkeypatch):
    monkeypatch.setenv("HCB_PAGE_CACHE", "1")
    pagecache.invalidate()
    first = client.get("/venues/gruene-hall")
    assert first.status_code == 200
    cached = client.get("/venues/gruene-hall")
    assert cached.headers.get("etag") == first.headers.get("etag")
    marker = "Cache Venue Page Waltz"
    _insert_event(slug="cache-venue-waltz", act=marker)
    stale = client.get("/venues/gruene-hall")
    assert marker not in stale.text
    import app as appmod
    appmod.after_data_change()
    fresh = client.get("/venues/gruene-hall")
    assert marker in fresh.text
    sitemap = client.get("/sitemap.xml").text
    assert "/venues/gruene-hall</loc>" in sitemap
    assert client.get("/gruene").status_code == 200
    assert client.get("/artists").status_code == 200
    redirected = client.get("/venue/gruene-hall", follow_redirects=False)
    assert redirected.status_code == 301


def test_filtered_luckenbach_chip_keeps_town_query(client):
    home = client.get("/?when=weekend").text
    assert 'href="/luckenbach?when=weekend"' in home
    assert 'href="/venues/luckenbach-texas?when=weekend"' not in home
    search = client.get("/?q=blues").text
    assert 'href="/luckenbach?q=blues"' in search
    unfiltered = client.get("/").text
    assert 'href="/venues/luckenbach-texas"' in unfiltered


def test_alias_and_unknown_venue_hits_do_not_write(client, monkeypatch):
    writes = []
    original = db.execute

    def wrapped(sql, params=()):
        text = " ".join(str(sql).split()).lower()
        if text.startswith(("insert", "update", "delete", "replace")):
            writes.append(text)
        return original(sql, params)

    monkeypatch.setattr(db, "execute", wrapped)
    for path in (
        "/venues/sam-s-burger-joint",
        "/venues/not-a-real-venue",
        "/venues/sam-s-burger-joint",
        "/venues/not-a-real-venue",
        "/venue/gruene-hall",
    ):
        client.get(path, follow_redirects=False)
    assert writes == []


def test_startup_backfill_completes_on_populated_db(tmp_path, monkeypatch):
    import threading

    db_path = tmp_path / "backfill.db"
    monkeypatch.setenv("HCB_SQLITE", str(db_path))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    db.SQLITE_PATH = db_path
    db.reset_connections()
    db.init_db()
    store.seed_if_empty()
    db.execute("DELETE FROM meta WHERE key = ?", ("slug_backfill_done",))
    venues.reset_slug_cache()

    finished = []
    errors = []

    def run():
        try:
            store.seed_if_empty()
            finished.append(True)
        except Exception as exc:
            errors.append(exc)

    thread = threading.Thread(target=run)
    thread.start()
    thread.join(8)
    db.reset_connections()
    assert not thread.is_alive(), "startup backfill deadlocked"
    assert errors == []
    assert finished == [True]


def test_cached_redirect_does_not_leak_utm_query(client, monkeypatch):
    monkeypatch.setenv("HCB_PAGE_CACHE", "1")
    pagecache.invalidate()
    tracked = client.get("/venues/luckenbach?utm_source=facebook", follow_redirects=False)
    assert tracked.status_code == 301
    assert tracked.headers["location"].split("?")[0] == "/venues/luckenbach-texas"
    assert tracked.headers["location"] == "/venues/luckenbach-texas?utm_source=facebook"
    plain = client.get("/venues/luckenbach", follow_redirects=False)
    assert plain.status_code == 301
    assert plain.headers["location"] == "/venues/luckenbach-texas"
    assert "utm_source" not in plain.headers["location"]
    other = client.get("/venues/luckenbach?utm_source=newsletter", follow_redirects=False)
    assert other.headers["location"] == "/venues/luckenbach-texas?utm_source=newsletter"


def test_cached_alias_redirect_and_unknown_404(client, monkeypatch):
    monkeypatch.setenv("HCB_PAGE_CACHE", "1")
    pagecache.invalidate()
    first = client.get("/venues/sam-s-burger-joint", follow_redirects=False)
    assert first.status_code == 301
    assert first.headers["location"].split("?")[0] == "/venues/sams-burger-joint"
    assert "max-age=60" in first.headers.get("cache-control", "")
    second = client.get("/venues/sam-s-burger-joint", follow_redirects=False)
    assert second.status_code == 301
    assert second.headers.get("etag") == first.headers.get("etag")
    missing = client.get("/venues/not-a-real-venue", follow_redirects=False)
    assert missing.status_code == 404
    assert "max-age=60" in missing.headers.get("cache-control", "")
    again = client.get("/venues/not-a-real-venue", follow_redirects=False)
    assert again.status_code == 404
    assert again.headers.get("etag") == missing.headers.get("etag")


def test_stored_event_redirects_are_single_hop(client):
    bardy = client.get("/event/2026-12-30-luckenbach-texas-john-bardy", follow_redirects=False)
    assert bardy.status_code == 301
    assert bardy.headers["location"] == "/venues/luckenbach-texas"
    landed = client.get(bardy.headers["location"], follow_redirects=False)
    assert landed.status_code == 200

    rows = db.query("SELECT slug, redirect_to, venue FROM slug_history WHERE redirect_to != ''")
    assert rows
    venue_landings = []
    for row in rows:
        target = (row.get("redirect_to") or "").split("?")[0]
        if not target.startswith("/"):
            continue
        response = client.get(target, follow_redirects=False)
        assert response.status_code not in {301, 302, 307, 308}, (row["slug"], target, response.status_code)
        if (row.get("venue") or "") in venues.FIRST_WAVE and not target.startswith("/event/"):
            venue_landings.append(target)
            assert target.startswith("/venues/"), (row["slug"], target)
    assert any(path == "/venues/luckenbach-texas" for path in venue_landings)


def test_phone_css_keeps_footer_single_column():
    css = (pathlib.Path(__file__).resolve().parents[1] / "static" / "styles.css").read_text(encoding="utf-8")
    block = css.split("@media (max-width: 860px)", 1)[1].split("@media", 1)[0]
    assert ".spotlight-grid, .picks-band, .foot-grid, .pair { grid-template-columns: 1fr; }" in block
    assert ".venue-gallery-grid { grid-template-columns: 1fr 1fr; }" in block
    assert ".spotlight-grid, .picks-band, .foot-grid, .pair, .venue-gallery-grid" not in css


def test_browse_heading_says_venues_not_rooms(client):
    home = client.get("/").text
    assert "Venues on the calendar" in home
    assert "Rooms on the calendar" not in home
    templates = pathlib.Path(__file__).resolve().parents[1] / "templates"
    for path in templates.glob("*.html"):
        text = path.read_text(encoding="utf-8").lower()
        assert "rooms on the calendar" not in text
        assert "tracked room" not in text
        assert "hill country rooms" not in text
        assert "local rooms" not in text
        assert "rooms worth the drive" not in text
    llms = client.get("/llms.txt").text.lower()
    assert "tracked hill country rooms" not in llms
    assert "tracked hill country venues" in llms
    for town in seo.LANDING_TOWNS:
        blob = f"{town['description']} {town['intro']}".lower()
        assert "front street rooms" not in blob
        assert "songwriter rooms" not in blob
        assert "flagship room" not in blob
        assert "those rooms" not in blob
        assert "two rooms" not in blob


def test_acceptance_17_public_copy_avoids_ai_tells(client):
    pages = [client.get(f"/venues/{slug}").text for _name, slug, _intro in FIRST_WAVE]
    pages.append(client.get("/").text)
    visible = []
    for html in pages:
        text = re.sub(r"<script\b[^>]*>.*?</script>", " ", html, flags=re.S | re.I)
        text = re.sub(r"<[^>]+>", " ", text)
        visible.append(unescape(text))
    blob = "\n".join(visible).lower()
    for phrase in AI_TELLS:
        assert phrase not in blob, phrase
    assert "that's not" not in blob
    for _name, _slug, intro in FIRST_WAVE:
        assert intro.lower() in blob


def test_venue_search_redirect_strips_q_and_page_but_keeps_utm(client):
    plain = client.get("/?q=Gruene%20Hall", follow_redirects=False)
    assert plain.status_code == 301
    assert plain.headers["location"] == "/venues/gruene-hall"
    paged = client.get("/?q=Gruene%20Hall&page=2&utm_source=facebook", follow_redirects=False)
    assert paged.status_code == 301
    assert paged.headers["location"].startswith("/venues/gruene-hall")
    assert "q=" not in paged.headers["location"]
    assert "page=" not in paged.headers["location"]
    assert "utm_source=facebook" in paged.headers["location"]


def test_venue_search_page_99_clamps_to_last_page(client):
    today = catalog.today_ct()
    db.execute("DELETE FROM events WHERE venue = ?", ("Gruene Hall",))
    for index in range(65):
        _insert_event(
            slug=f"clamp-gruene-{index:02d}",
            act=f"Clamp Act {index:02d}",
            date=(today + dt.timedelta(days=index // 3)).isoformat(),
        )
    response = client.get("/?q=Gruene%20Hall&page=99", follow_redirects=False)
    assert response.status_code == 301
    assert response.headers["location"] == "/venues/gruene-hall/page/2"
    landed = client.get(response.headers["location"], follow_redirects=False)
    assert landed.status_code == 200


def test_404_cache_evicted_when_venue_becomes_valid(client, monkeypatch):
    monkeypatch.setenv("HCB_PAGE_CACHE", "1")
    pagecache.invalidate()
    missing = client.get("/venues/tapatio-springs-resort", follow_redirects=False)
    assert missing.status_code == 404
    cached = client.get("/venues/tapatio-springs-resort", follow_redirects=False)
    assert cached.status_code == 404
    monkeypatch.setattr(venues, "FIRST_WAVE", venues.FIRST_WAVE + ("Tapatio Springs Resort",))
    venues.reset_slug_cache()
    monkeypatch.setitem(venues.VENUE_TOWNS, "Tapatio Springs Resort", "Boerne")
    monkeypatch.setitem(venues.VENUE_AREAS, "Tapatio Springs Resort", "Boerne")
    venues.sync_page_state()
    opened = client.get("/venues/tapatio-springs-resort", follow_redirects=False)
    assert opened.status_code == 200


def test_page_state_schema_runs_once_per_process(client, monkeypatch):
    venues._page_state_ready = False
    calls = []
    original = db.execute

    def wrapped(sql, params=()):
        if "CREATE TABLE IF NOT EXISTS venue_page_state" in str(sql):
            calls.append(sql)
        return original(sql, params)

    monkeypatch.setattr(db, "execute", wrapped)
    client.get("/venues/gruene-hall")
    client.get("/sitemap.xml")
    client.get("/venues")
    assert len(calls) == 1


def test_sitemap_lastmod_rolls_when_weekend_block_shifts(client, monkeypatch):
    friday = dt.date(2027, 1, 1)
    monday = dt.date(2027, 1, 4)
    monkeypatch.setattr(catalog, "today_ct", lambda: friday)
    db.execute("DELETE FROM events WHERE venue = ?", ("Gruene Hall",))
    _insert_event(slug="weekend-shift-show", act="Weekend Shift Show", date="2027-01-02")
    venues.sync_page_state(today=friday)
    db.execute("UPDATE venue_page_state SET lastmod = ? WHERE slug = ?", ("2027-01-01", "gruene-hall"))
    monkeypatch.setattr(catalog, "today_ct", lambda: monday)
    venues.sync_page_state(today=monday)
    assert venues.page_lastmod("gruene-hall") == "2027-01-04"


def test_sitemap_logs_venue_row_failures(client, monkeypatch, caplog):
    def boom():
        raise RuntimeError("sitemap venue rows failed")

    monkeypatch.setattr(venues, "published_sitemap_rows", boom)
    with caplog.at_level("ERROR"):
        response = client.get("/sitemap.xml")
    assert response.status_code == 200
    assert "venue sitemap rows failed" in caplog.text


def test_cached_home_redirect_does_not_poison_plain_paths(client, monkeypatch):
    monkeypatch.setenv("HCB_PAGE_CACHE", "1")
    pagecache.invalidate()
    home = client.get("/")
    assert home.status_code == 200
    redirected = client.get("/?q=Gruene%20Hall", follow_redirects=False)
    assert redirected.status_code == 301
    again = client.get("/")
    assert again.status_code == 200
    assert "Gruene Hall Schedule" not in again.text

    pagecache.invalidate()
    query_first = client.get("/?q=Gruene%20Hall", follow_redirects=False)
    assert query_first.status_code == 301
    plain = client.get("/")
    assert plain.status_code == 200

    pagecache.invalidate()
    page2 = client.get("/upcoming/page/2")
    if page2.status_code == 200:
        queried = client.get("/upcoming/page/2?q=Gruene%20Hall", follow_redirects=False)
        assert queried.status_code == 301
        plain2 = client.get("/upcoming/page/2")
        assert plain2.status_code == 200
        pagecache.invalidate()
        queried_first = client.get("/upcoming/page/2?q=Gruene%20Hall", follow_redirects=False)
        assert queried_first.status_code == 301
        plain_after = client.get("/upcoming/page/2")
        assert plain_after.status_code == 200


def test_event_redirect_carries_current_utm_on_first_and_repeat(client, monkeypatch):
    monkeypatch.setenv("HCB_PAGE_CACHE", "1")
    pagecache.invalidate()
    store.record_slug(
        "old-utm-event",
        redirect_to="/venues/gruene-hall",
        venue="Gruene Hall",
        town="Gruene",
        act="Old UTM Event",
    )
    first = client.get("/event/old-utm-event?utm_source=facebook", follow_redirects=False)
    assert first.status_code == 301
    assert first.headers["location"] == "/venues/gruene-hall?utm_source=facebook"
    repeat = client.get("/event/old-utm-event?utm_source=facebook", follow_redirects=False)
    assert repeat.status_code == 301
    assert repeat.headers["location"] == "/venues/gruene-hall?utm_source=facebook"
    plain = client.get("/event/old-utm-event", follow_redirects=False)
    assert plain.headers["location"] == "/venues/gruene-hall"
    other = client.get("/event/old-utm-event?utm_source=newsletter", follow_redirects=False)
    assert other.headers["location"] == "/venues/gruene-hall?utm_source=newsletter"


def test_luckenbach_page_99_clamps(client):
    today = catalog.today_ct()
    db.execute("DELETE FROM events WHERE venue = ?", ("Luckenbach Texas",))
    for index in range(65):
        _insert_event(
            slug=f"clamp-luck-{index:02d}",
            act=f"Luck Clamp {index:02d}",
            venue="Luckenbach Texas",
            area="Luckenbach",
            group_name="Luckenbach",
            date=(today + dt.timedelta(days=index // 3)).isoformat(),
        )
    town = client.get("/luckenbach?page=99", follow_redirects=False)
    assert town.status_code == 301
    assert town.headers["location"] == "/venues/luckenbach-texas/page/2"
    alias = client.get("/venues/luckenbach?page=99", follow_redirects=False)
    assert alias.status_code == 301
    assert alias.headers["location"] == "/venues/luckenbach-texas/page/2"


def test_lastmod_does_not_bump_when_weekend_block_is_unchanged(client, monkeypatch):
    venues.sync_page_state()
    before = venues.page_lastmod("gruene-hall")
    db.execute("UPDATE venue_page_state SET lastmod = ? WHERE slug = ?", ("2026-12-30", "gruene-hall"))
    venues.sync_page_state()
    assert venues.page_lastmod("gruene-hall") == "2026-12-30"
    assert before


def test_sitemap_does_not_resync_venue_state(client, monkeypatch):
    calls = []
    original = venues.sync_page_state

    def wrapped(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(venues, "sync_page_state", wrapped)
    response = client.get("/sitemap.xml")
    assert response.status_code == 200
    assert calls == []


def test_refresh_syncs_venue_pages_once(client, monkeypatch):
    calls = []
    original = venues.sync_page_state

    def wrapped(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(venues, "sync_page_state", wrapped)
    store.upsert_scraped({"events": [], "venue_health": {}})
    assert calls == []
    import app as appmod
    appmod.after_data_change()
    assert calls == [1]


def _seed_luckenbach_pages():
    today = catalog.today_ct()
    db.execute("DELETE FROM events WHERE venue = ?", ("Luckenbach Texas",))
    for index in range(65):
        _insert_event(
            slug=f"alias-page-{index:02d}",
            act=f"Luck Page {index:02d}",
            venue="Luckenbach Texas",
            area="Luckenbach",
            group_name="Luckenbach",
            date=(today + dt.timedelta(days=index // 3)).isoformat(),
        )


def test_venue_alias_redirect_cache_keeps_page_query(client, monkeypatch):
    monkeypatch.setenv("HCB_PAGE_CACHE", "1")
    _seed_luckenbach_pages()
    pagecache.invalidate()
    paged = client.get("/venues/luckenbach?page=2", follow_redirects=False)
    assert paged.status_code == 301
    assert paged.headers["location"].split("?")[0] == "/venues/luckenbach-texas/page/2"
    plain = client.get("/venues/luckenbach", follow_redirects=False)
    assert plain.status_code == 301
    assert plain.headers["location"].split("?")[0] == "/venues/luckenbach-texas"

    pagecache.invalidate()
    plain_first = client.get("/venues/luckenbach", follow_redirects=False)
    assert plain_first.status_code == 301
    assert plain_first.headers["location"].split("?")[0] == "/venues/luckenbach-texas"
    paged_after = client.get("/venues/luckenbach?page=2", follow_redirects=False)
    assert paged_after.status_code == 301
    assert paged_after.headers["location"].split("?")[0] == "/venues/luckenbach-texas/page/2"
    assert pagecache.cache_key("/venues/luckenbach", "page=2") == "/venues/luckenbach?page=2"
    assert pagecache.cache_key("/venues/luckenbach", "") == "/venues/luckenbach"


def test_empty_venue_lastmod_stays_put_across_weekend_days(client, monkeypatch):
    friday = dt.date(2027, 1, 1)
    saturday = dt.date(2027, 1, 2)
    sunday = dt.date(2027, 1, 3)
    monday = dt.date(2027, 1, 4)
    db.execute("DELETE FROM events WHERE venue = ?", ("Krause's Cafe",))
    monkeypatch.setattr(catalog, "today_ct", lambda: friday)
    venues.sync_page_state(today=friday)
    db.execute("UPDATE venue_page_state SET lastmod = ? WHERE slug = ?", ("2026-12-30", "krauses-cafe"))
    for day in (saturday, sunday, monday):
        monkeypatch.setattr(catalog, "today_ct", lambda day=day: day)
        venues.sync_page_state(today=day)
        assert venues.page_lastmod("krauses-cafe") == "2026-12-30"
        assert "weekend_range" not in venues.content_payload("Krause's Cafe", day)


def test_daily_rollover_logs_venue_sync_errors(client, monkeypatch, caplog):
    pagecache._chicago_date = "2027-01-01"
    monkeypatch.setattr(pagecache, "chicago_today", lambda: "2027-01-02")

    def boom(*args, **kwargs):
        raise RuntimeError("rollover sync failed")

    monkeypatch.setattr(venues, "sync_page_state", boom)
    with caplog.at_level("ERROR"):
        pagecache.expire_if_chicago_date_changed()
    assert "venue page state sync failed after Chicago date rollover" in caplog.text
    assert "rollover sync failed" in caplog.text
