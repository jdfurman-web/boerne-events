import datetime as dt
import json
import re
from zoneinfo import ZoneInfo

from html import unescape

import artists
import catalog
import db
import seo
import store

CT = ZoneInfo("America/Chicago")
TOWN_SLUGS = (
    "boerne", "comfort", "luckenbach", "fredericksburg", "gruene",
    "new-braunfels", "helotes", "bandera", "north-sa",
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


def _meta(html, name=None, prop=None):
    if name:
        match = re.search(rf'<meta name="{re.escape(name)}" content="([^"]*)"', html)
    else:
        match = re.search(rf'<meta property="{re.escape(prop)}" content="([^"]*)"', html)
    assert match, name or prop
    return match.group(1)


def _title(html):
    match = re.search(r"<title>(.*?)</title>", html)
    assert match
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
        "act": fields.get("act") or "SEO Test Act",
        "time": fields.get("time") or "8pm",
        "ticket": fields.get("ticket") or "https://example.com/tickets",
        "source": fields.get("source") or "https://example.com/calendar",
        "price": fields.get("price") or "$25–$40",
        "description": fields.get("description") or "SEO fixture",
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


def test_keyword_titles_and_meta_descriptions(client):
    pages = {
        "/": (seo.HOME_TITLE, seo.HOME_DESCRIPTION),
        "/venues": (seo.VENUES_TITLE, seo.VENUES_DESCRIPTION),
        "/submit": (seo.SUBMIT_TITLE, seo.SUBMIT_DESCRIPTION),
    }
    for slug in TOWN_SLUGS:
        if slug == "luckenbach":
            redirected = client.get("/luckenbach", follow_redirects=False)
            assert redirected.status_code == 301
            assert redirected.headers["location"].startswith("/venues/luckenbach-texas")
            continue
        page = seo.town_page(slug)
        pages[f"/{slug}"] = (page["title"], page["description"])

    for path, (title, description) in pages.items():
        response = client.get(path)
        assert response.status_code == 200, path
        html = response.text
        assert _title(html) == title, path
        assert unescape(_meta(html, name="description")) == description, path
        assert unescape(_meta(html, prop="og:description")) == description, path
        assert unescape(_meta(html, name="twitter:description")) == description, path
        if path == "/bandera":
            assert description == (
                "Live country music, honky-tonks, and weekend events in Bandera, TX — including "
                "11th Street Cowboy Bar and Flying L Ranch."
            )
        elif path == "/gruene":
            assert description == (
                "Live music and events in Gruene and nearby New Braunfels, with dance-hall nights, "
                "weekend listings and venues updated daily."
            )
        else:
            assert 130 <= len(description) <= 165, (path, len(description))
        canonical = _canonical(html)
        expected = "http://testserver" + (path if path != "/" else "/")
        assert canonical == expected, (path, canonical)

    home = client.get("/").text
    for town in (
        "Boerne", "Comfort", "Luckenbach", "Fredericksburg", "Gruene",
        "New Braunfels", "Helotes", "Bandera", "North San Antonio",
    ):
        assert town in seo.HOME_DESCRIPTION
        assert town in home
    assert "Texas Hill Country music venues" in seo.VENUES_TITLE.lower() or "Texas Hill Country Music Venues" in seo.VENUES_TITLE
    assert "submit a hill country event" in seo.SUBMIT_TITLE.lower()
    assert "<h1>Your Texas Hill Country live music and events guide, in one place.</h1>" in home


def test_town_landing_pages_filter_and_copy(client):
    titles = set()
    headings = set()
    descriptions = set()
    for slug in TOWN_SLUGS:
        page = seo.town_page(slug)
        response = client.get(f"/{slug}", follow_redirects=(slug == "luckenbach"))
        if slug == "luckenbach":
            assert response.status_code == 200
            assert "Luckenbach Texas Schedule" in response.text
            weekend = client.get("/luckenbach?when=weekend", follow_redirects=False)
            assert weekend.status_code == 200
            assert 'name="robots" content="noindex,follow"' in weekend.text
            assert 'href="/venues/luckenbach-texas"' in weekend.text
            continue
        assert response.status_code == 200
        html = response.text
        titles.add(page["title"])
        headings.add(page["h1"])
        descriptions.add(page["description"])
        visible = unescape(html)
        assert f"<h1>{page['h1']}</h1>" in visible
        assert page["intro"] in visible
        assert _canonical(html) == f"http://testserver/{slug}"
        filtered = catalog.filter_events(store.upcoming_events(), town=slug)
        if filtered:
            assert filtered[0]["act"] in visible
            other = next(
                (event for event in store.upcoming_events() if catalog.town_for(event) != page["group"]),
                None,
            )
            if other:
                assert other["act"] not in visible or catalog.town_for(other) == page["group"]
        weekend = client.get(f"/{slug}?when=weekend")
        assert weekend.status_code == 200
        search = client.get(f"/{slug}?q=Hall")
        assert search.status_code == 200
        music = client.get(f"/{slug}?when=music")
        assert music.status_code == 200
    assert len(titles) == 8
    assert len(headings) == 8
    assert len(descriptions) == 8

    gruene_events = catalog.filter_events(store.upcoming_events(), town="gruene")
    nb_events = catalog.filter_events(store.upcoming_events(), town="new-braunfels")
    assert {e["slug"] for e in gruene_events} == {e["slug"] for e in nb_events}
    if gruene_events:
        assert gruene_events[0]["act"] in unescape(client.get("/gruene").text)
        assert gruene_events[0]["act"] in unescape(client.get("/new-braunfels").text)

    compat = client.get("/?town=boerne")
    assert compat.status_code == 200
    boerne = catalog.filter_events(store.upcoming_events(), town="boerne")
    if boerne:
        assert boerne[0]["act"] in compat.text
    home = client.get("/").text
    for slug in TOWN_SLUGS:
        href = "/venues/luckenbach-texas" if slug == "luckenbach" else f"/{slug}"
        assert f'href="{href}' in home


def test_homepage_intro_and_event_internal_links(client):
    home = client.get("/")
    assert home.status_code == 200
    html = home.text
    intro = re.search(r'<p class="guide-intro">(.*?)</p>', html, re.S)
    assert intro
    text = re.sub(r"<[^>]+>", "", intro.group(1))
    words = text.split()
    assert 60 <= len(words) <= 90
    for href in (
        "/boerne", "/comfort", "/venues/luckenbach-texas", "/fredericksburg", "/gruene",
        "/new-braunfels", "/helotes", "/bandera", "/north-sa",
    ):
        assert f'href="{href}"' in intro.group(1)
    assert 'href="/venues/free-roam-brewing-company"' in intro.group(1)
    for stage in (
        "Gruene Hall",
        "John T. Floore's Country Store",
        "Krause's Cafe",
        "Singing Water Vineyards",
        "Free Roam Brewing",
        "Sam's Burger Joint",
    ):
        assert stage in text

    event = next(e for e in store.upcoming_events() if e["venue"] == "Gruene Hall")
    page = client.get(f"/event/{event['slug']}")
    assert page.status_code == 200
    slug = seo.landing_slug_for(event)
    label = seo.town_page(slug)["label"]
    assert f'href="/{slug}"' in page.text
    assert f"More in {label}" in page.text
    assert 'href="/venues"' in page.text
    assert "All Hill Country venues" in page.text


def test_sitemap_towns_and_lastmod(client):
    sitemap = client.get("/sitemap.xml")
    assert sitemap.status_code == 200
    xml = sitemap.text
    for slug in TOWN_SLUGS:
        assert f"/{{slug}}".replace("{slug}", slug) in xml or f"/{slug}</loc>" in xml
        if slug == "luckenbach":
            assert "/luckenbach</loc>" not in xml
            assert "/venues/luckenbach-texas</loc>" in xml
            continue
        assert f"/{slug}</loc>" in xml
    assert "<lastmod>" in xml
    stamps = re.findall(r"<lastmod>([^<]+)</lastmod>", xml)
    assert stamps
    assert all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", stamp) for stamp in stamps)
    db.set_meta("last_refresh", "2026-12-27T08:37:22-06:00")
    refreshed = client.get("/sitemap.xml").text
    assert "<lastmod>2026-12-27</lastmod>" in refreshed


def test_llms_txt_and_robots(client):
    llms = client.get("/llms.txt")
    assert llms.status_code == 200
    assert "text/plain" in llms.headers.get("content-type", "")
    assert "charset=utf-8" in llms.headers.get("content-type", "").lower()
    body = llms.text
    for path in ("/events.json", "/venues", "/submit", "/subscribe", *("/" + slug for slug in TOWN_SLUGS if slug != "luckenbach")):
        assert path in body
    assert "/venues/luckenbach-texas" in body
    assert "Boerne" in body and "North San Antonio" in body

    robots = client.get("/robots.txt")
    assert robots.status_code == 200
    text = robots.text
    for agent in ("OAI-SearchBot", "ChatGPT-User", "PerplexityBot", "Claude-SearchBot", "Googlebot"):
        assert f"User-agent: {agent}" in text
    assert "User-agent: *" in text
    assert "Disallow: /admin" in text
    assert "Allow: /" in text
    assert "Sitemap:" in text
    assert "/sitemap.xml" in text
    blocks = text.split("User-agent:")
    for agent in ("OAI-SearchBot", "ChatGPT-User", "PerplexityBot", "Claude-SearchBot", "Googlebot", "*"):
        block = next(part for part in blocks if part.strip().startswith(agent))
        assert "Allow: /" in block
        assert "Disallow: /admin" in block


def test_jsonld_home_towns_venues_and_events(client):
    home_blocks = _jsonld_blocks(client.get("/").text)
    website = next(block for block in home_blocks if block.get("@type") == "WebSite")
    assert website["potentialAction"]["@type"] == "SearchAction"
    assert "/?q={search_term_string}" in website["potentialAction"]["target"]
    item_list = next(block for block in home_blocks if block.get("@type") == "ItemList")
    assert item_list["itemListElement"]
    first = item_list["itemListElement"][0]
    assert first["@type"] == "ListItem"
    assert first["position"] == 1
    assert "/event/" in first["url"]
    assert first["name"]

    for slug in TOWN_SLUGS:
        response = client.get(f"/{slug}", follow_redirects=True)
        blocks = _jsonld_blocks(response.text)
        if slug == "luckenbach":
            graph = next(block for block in blocks if "@graph" in block)
            assert graph["@graph"]
            continue
        assert any(block.get("@type") == "WebSite" for block in blocks)
        town_list = next(block for block in blocks if block.get("@type") == "ItemList")
        assert "itemListElement" in town_list

    venue_blocks = _jsonld_blocks(client.get("/venues").text)
    venues = next(block for block in venue_blocks if block.get("@type") == "ItemList")
    items = venues["itemListElement"]
    assert len(items) == 41
    types = set()
    for entry in items:
        item = entry["item"]
        raw_type = item["@type"]
        if isinstance(raw_type, list):
            types.update(raw_type)
        else:
            types.add(raw_type)
        assert item["name"]
        assert item["url"]
        address = item["address"]
        assert address["@type"] == "PostalAddress"
        assert address["addressRegion"] == "TX"
        assert address["addressCountry"] == "US"
        assert address["streetAddress"]
        assert address["postalCode"]
        assert address["addressLocality"]
    assert "MusicVenue" in types or "LocalBusiness" in types
    assert "LocalBusiness" in types or "MusicVenue" in types

    music = _insert_event(slug="seo-music-price", price="$25–$40", category="Music", venue="Gruene Hall")
    music_page = client.get("/event/seo-music-price")
    music_ld = next(block for block in _jsonld_blocks(music_page.text) if block.get("@type") in {"MusicEvent", "Event"})
    assert music_ld["@type"] == "MusicEvent"
    start = music_ld["startDate"]
    expected_offset = dt.datetime.fromisoformat(music["date"]).replace(hour=20, tzinfo=CT).isoformat(timespec="seconds")[-6:]
    assert start.endswith(expected_offset)
    assert start.startswith(music["date"] + "T20:00:00")
    assert "performer" not in music_ld
    assert "endDate" not in music_ld
    assert music_ld["offers"]["validFrom"]
    assert music_ld["location"]["@type"] == "MusicVenue"
    address = music_ld["location"]["address"]
    assert address["@type"] == "PostalAddress"
    assert address["streetAddress"] == "1281 Gruene Rd"
    assert address["addressLocality"] == "New Braunfels"
    assert address["postalCode"] == "78130"
    assert music_ld["offers"]["price"] == "25"
    assert music_ld["offers"]["priceCurrency"] == "USD"
    assert music_ld["offers"]["url"] == "https://example.com/tickets"

    market = _insert_event(
        slug="seo-market",
        category="Festival/Market",
        venue="Boerne Market Days",
        area="Boerne",
        group_name="Boerne",
        act="Market Day",
        price="Free",
        time="9am",
    )
    market_ld = next(
        block for block in _jsonld_blocks(client.get("/event/seo-market").text)
        if block.get("@type") in {"MusicEvent", "Event"}
    )
    assert market_ld["@type"] == "Event"
    assert market_ld["location"]["@type"] == "Place"
    assert market_ld["offers"]["price"] == "0"
    assert market_ld["offers"]["priceCurrency"] == "USD"
    assert "endDate" not in market_ld
    assert market["act"]

    farmers = _insert_event(
        slug="seo-cibolo-market",
        category="Festival/Market",
        venue="Cibolo Farmers Market at Herff Farm",
        area="Boerne",
        group_name="Boerne",
        act="Farmers Market at Herff Farm",
        price="Free",
        time="9am",
    )
    farmers_ld = next(
        block for block in _jsonld_blocks(client.get("/event/seo-cibolo-market").text)
        if block.get("@type") in {"MusicEvent", "Event"}
    )
    assert farmers_ld["@type"] == "Event"
    assert farmers_ld["location"]["@type"] == "Place"
    assert farmers_ld["location"]["address"]["streetAddress"] == "33 Herff Rd"
    venue_items = {
        entry["item"]["name"]: entry["item"]
        for entry in items
    }
    for name in (
        "Cibolo Farmers Market at Herff Farm",
        "Boerne Farmers Market",
        "Gruene Market Days",
        "New Braunfels Farmers Market",
        "Fredericksburg Trade Days",
        "Helotes MarketPlace",
        "Bandera Market Days",
    ):
        assert venue_items[name]["@type"] == "LocalBusiness"
        assert "MusicVenue" not in str(venue_items[name]["@type"])
    assert farmers["venue"] == "Cibolo Farmers Market at Herff Farm"


def _event_ld(**fields):
    event = {
        "slug": fields.get("slug") or "jsonld-fixture",
        "date": fields.get("date") or catalog.today_ct().isoformat(),
        "venue": fields.get("venue") or "Gruene Hall",
        "area": fields.get("area") or "Gruene",
        "group_name": fields.get("group_name") or "Gruene / New Braunfels",
        "category": fields.get("category") or "Music",
        "act": fields.get("act") or "JSON-LD Fixture",
        "time": fields.get("time") or "8pm",
        "ticket": fields.get("ticket") if "ticket" in fields else "https://example.com/tickets",
        "source": fields.get("source") or "https://example.com/calendar",
        "price": fields.get("price") if "price" in fields else "$15",
        "description": fields.get("description") or "JSON-LD fixture",
    }
    if "created_at" in fields:
        event["created_at"] = fields["created_at"]
    if "end_time" in fields:
        event["end_time"] = fields["end_time"]
    return seo.event_jsonld(
        event,
        page_url="https://hillcountrybeat.com/event/jsonld-fixture",
        description=event["description"],
        image_url="https://hillcountrybeat.com/static/og-image.jpg",
        place={"address": "1281 Gruene Rd, New Braunfels, TX 78130"},
    )


def test_offer_price_rules_never_invent_amounts():
    free = _event_ld(price="Free")
    assert free["offers"]["price"] == "0"
    assert free["offers"]["priceCurrency"] == "USD"

    flagged_free = _event_ld(price="free admission")
    assert flagged_free["offers"]["price"] == "0"

    single = _event_ld(price="$15")
    assert single["offers"]["price"] == "15"

    ranged = _event_ld(price="$10-$25")
    assert ranged["offers"]["price"] == "10"

    cents_range = _event_ld(price="$10.00-$70.00")
    assert cents_range["offers"]["price"] == "10"

    door = _event_ld(price="$20 adv / $25 door")
    assert door["offers"]["price"] == "20"

    unparseable = _event_ld(price="Ticketed", date=catalog.today_ct().isoformat())
    assert "price" not in unparseable["offers"]
    assert "priceCurrency" not in unparseable["offers"]
    assert unparseable["offers"]["url"] == "https://example.com/tickets"
    assert unparseable["offers"]["availability"] == "https://schema.org/InStock"

    empty = _event_ld(price="", ticket="")
    assert "price" not in empty["offers"]
    assert "priceCurrency" not in empty["offers"]
    assert empty["offers"]["url"] == "https://hillcountrybeat.com/event/jsonld-fixture"
    assert empty["offers"].get("price") != "0"


def test_end_date_fallback_and_stored_end_time():
    day = catalog.today_ct().isoformat()
    fallback = _event_ld(time="8pm")
    assert "endDate" not in fallback
    assert fallback["startDate"].startswith(day + "T20:00:00")

    ranged = _event_ld(time="6pm–9pm")
    assert ranged["startDate"].startswith(day + "T18:00:00")
    assert ranged["endDate"].startswith(day + "T21:00:00")
    assert ranged["endDate"] != ranged["startDate"]

    stored = _event_ld(time="8pm", end_time="11pm")
    assert stored["endDate"].startswith(day + "T23:00:00")

    inferred = _event_ld(time="6:30–10:30pm")
    assert inferred["startDate"].startswith(day + "T18:30:00")
    assert inferred["endDate"].startswith(day + "T22:30:00")


def test_tba_and_all_day_start_dates_are_date_only(client):
    day = catalog.today_ct().isoformat()
    tba = _event_ld(time="TBA")
    all_day = _event_ld(time="All day")
    assert tba["startDate"] == day
    assert all_day["startDate"] == day
    assert "T" not in tba["startDate"]

    _insert_event(slug="schema-tba-start", act="TBA Start Show", time="TBA")
    _insert_event(slug="schema-all-day-start", act="All Day Start Show", time="All day")
    tba_ld = _page_event_ld(client.get("/event/schema-tba-start").text)
    all_day_ld = _page_event_ld(client.get("/event/schema-all-day-start").text)
    assert tba_ld["startDate"] == day
    assert all_day_ld["startDate"] == day
    venue_html = client.get("/venues/gruene-hall").text
    assert _venue_event_ld(venue_html, "TBA Start Show")["startDate"] == day
    assert _venue_event_ld(venue_html, "All Day Start Show")["startDate"] == day


def test_valid_from_uses_created_at_and_omits_when_missing():
    missing = _event_ld()
    assert "validFrom" not in missing["offers"]

    winter = _event_ld(created_at="2026-12-01T08:15:00-06:00")
    assert winter["offers"]["validFrom"] == "2026-12-01T08:15:00-06:00"

    utc = _event_ld(created_at="2026-07-01T13:00:00+00:00")
    assert utc["offers"]["validFrom"] == "2026-07-01T08:00:00-05:00"

    naive = _event_ld(created_at="2026-12-15T09:30:00")
    assert naive["offers"]["validFrom"] == "2026-12-15T09:30:00-06:00"


def test_scrape_upsert_keeps_first_seen_created_at(client):
    event = next(e for e in store.upcoming_events() if e.get("created_at"))
    original = event["created_at"]
    prev_events, prev_health = store.previous_from_db()
    payload_events = [row for rows in prev_events.values() for row in rows]
    store.upsert_scraped({"events": payload_events, "venue_health": prev_health})
    refreshed = store.event_by_slug(event["slug"])
    assert refreshed["created_at"] == original


def test_performer_only_when_artist_directory_matches(client):
    unmatched = _event_ld(act="Unlisted Porch Trio")
    assert "performer" not in unmatched
    assert unmatched["name"] == "Unlisted Porch Trio"
    assert unmatched["organizer"]["name"] == "Gruene Hall"

    _insert_event(slug="seo-two-tons-visible", act="Two Ton Tuesday Holiday Show")
    matched = _event_ld(act="Two Ton Tuesday Holiday Show")
    performer = matched["performer"]
    assert performer["@type"] == "MusicGroup"
    assert performer["name"] == "Two Tons of Steel"
    assert performer["url"] == "https://hillcountrybeat.com/artists/two-tons-of-steel"
    assert performer["url"].startswith("https://")
    assert "https://www.twotons.com/" in performer["sameAs"]


def _page_event_ld(html):
    return next(block for block in _jsonld_blocks(html) if block.get("@type") in {"MusicEvent", "Event"})


def _venue_event_ld(html, name):
    graph = next(block for block in _jsonld_blocks(html) if "@graph" in block)
    item_list = next(node for node in graph["@graph"] if node.get("@type") == "ItemList")
    return next(entry["item"] for entry in item_list["itemListElement"] if entry["item"]["name"] == name)


def test_schema_omits_unknown_price_and_keeps_free_zero(client):
    unknown = _insert_event(slug="schema-unknown-price", act="Unknown Price Show", price="Ticketed")
    free = _insert_event(slug="schema-free-price", act="Free Price Show", price="Free")
    unknown_ld = _page_event_ld(client.get("/event/schema-unknown-price").text)
    free_ld = _page_event_ld(client.get("/event/schema-free-price").text)
    assert "price" not in unknown_ld["offers"]
    assert "priceCurrency" not in unknown_ld["offers"]
    assert unknown_ld["offers"].get("price") != "0"
    assert free_ld["offers"]["price"] == "0"
    assert free_ld["offers"]["priceCurrency"] == "USD"

    venue_html = client.get("/venues/gruene-hall").text
    venue_unknown = _venue_event_ld(venue_html, "Unknown Price Show")
    venue_free = _venue_event_ld(venue_html, "Free Price Show")
    assert "price" not in venue_unknown["offers"]
    assert "priceCurrency" not in venue_unknown["offers"]
    assert venue_free["offers"]["price"] == "0"
    assert venue_free["offers"]["priceCurrency"] == "USD"
    home_blocks = _jsonld_blocks(client.get("/").text)
    assert all(block.get("@type") not in {"MusicEvent", "Event"} for block in home_blocks)
    assert unknown["slug"] and free["slug"]


def test_schema_performer_uses_artist_index_and_hides_404_urls(client, tmp_path, monkeypatch):
    unmatched = _insert_event(slug="schema-unmatched-headliner", act="Invented Headliner Night")
    unmatched_ld = _page_event_ld(client.get("/event/schema-unmatched-headliner").text)
    assert "performer" not in unmatched_ld
    assert unmatched["act"] == "Invented Headliner Night"

    visible = _insert_event(slug="schema-visible-artist", act="Two Ton Tuesday Holiday Show")
    visible_ld = _page_event_ld(client.get("/event/schema-visible-artist").text)
    assert visible_ld["performer"]["name"] == "Two Tons of Steel"
    assert visible_ld["performer"]["url"].endswith("/artists/two-tons-of-steel")
    venue_visible = _venue_event_ld(client.get("/venues/gruene-hall").text, "Two Ton Tuesday Holiday Show")
    assert venue_visible["performer"]["url"].endswith("/artists/two-tons-of-steel")
    assert visible["slug"]

    override = tmp_path / "artist_visibility.json"
    monkeypatch.setattr(artists, "VISIBILITY_PATH", override)
    override.write_text(json.dumps({"force_hide": ["caleb-jolley"], "force_show": []}), encoding="utf-8")
    artists.reset_cache()
    hidden_event = _insert_event(slug="schema-hidden-artist", act="Caleb Jolley")
    assert not artists.artist_is_visible("caleb-jolley")
    hidden_page = client.get("/artists/caleb-jolley", follow_redirects=False)
    assert hidden_page.status_code == 404
    hidden_ld = _page_event_ld(client.get("/event/schema-hidden-artist").text)
    performer = hidden_ld["performer"]
    assert performer["name"] == "Caleb Jolley"
    assert "url" not in performer
    assert "sameAs" not in performer
    venue_hidden = _venue_event_ld(client.get("/venues/gruene-hall").text, "Caleb Jolley")
    assert venue_hidden["performer"]["name"] == "Caleb Jolley"
    assert "url" not in venue_hidden["performer"]
    assert hidden_event["slug"]


def test_schema_end_date_only_when_source_has_end_time(client):
    no_end = _insert_event(slug="schema-no-end", act="No End Show", time="8pm")
    ranged = _insert_event(slug="schema-range-end", act="Range End Show", time="6pm–9pm")
    no_end_ld = _page_event_ld(client.get("/event/schema-no-end").text)
    ranged_ld = _page_event_ld(client.get("/event/schema-range-end").text)
    assert "endDate" not in no_end_ld
    assert ranged_ld["endDate"] != ranged_ld["startDate"]
    assert ranged_ld["endDate"].endswith("T21:00:00" + ranged_ld["startDate"][-6:])
    venue_html = client.get("/venues/gruene-hall").text
    assert "endDate" not in _venue_event_ld(venue_html, "No End Show")
    assert "endDate" in _venue_event_ld(venue_html, "Range End Show")
    assert no_end["slug"] and ranged["slug"]
    assert "aggregateRating" not in no_end_ld
