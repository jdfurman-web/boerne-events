import json
import re
from html import unescape

import catalog
import db
import seo
import store

TOWN_ORDER = [town for town, _label in catalog.TOWNS]


def _jsonld_blocks(html):
    blocks = []
    marker = 'application/ld+json">'
    rest = html
    while marker in rest:
        rest = rest.split(marker, 1)[1]
        raw, rest = rest.split("</script>", 1)
        blocks.append(json.loads(raw))
    return blocks


def _section_html(html, anchor):
    match = re.search(
        rf'<section class="wrap venue-town-section" id="{re.escape(anchor)}">(.*?)</section>',
        html,
        re.S,
    )
    assert match, anchor
    return match.group(1)


def _venue_names(html):
    names = re.findall(r'<article class="venue-row">\s*<div class="venue-copy">\s*<h3>(.*?)</h3>', html, re.S)
    return [re.sub(r"<[^>]+>", "", name) for name in names]


def test_venue_sort_name_ignores_leading_the():
    names = [
        "The Longhorn at Way Back Texas",
        "Wildhorse Saloon",
        "Arkey Blue's Silver Dollar",
        "The Pearl",
        "Sam's Burger Joint",
        "The Bevy Hotel",
        "Cave Without a Name",
    ]
    ordered = sorted(names, key=catalog.venue_sort_name)
    assert ordered == [
        "Arkey Blue's Silver Dollar",
        "The Bevy Hotel",
        "Cave Without a Name",
        "The Longhorn at Way Back Texas",
        "The Pearl",
        "Sam's Burger Joint",
        "Wildhorse Saloon",
    ]


def test_venues_grouped_in_nav_town_order(client):
    html = client.get("/venues").text
    anchors = re.findall(r'<section class="wrap venue-town-section" id="([^"]+)">', html)
    assert anchors == [catalog.town_slug(town) for town in TOWN_ORDER]
    headings = re.findall(
        r'<section class="wrap venue-town-section" id="[^"]+">\s*<h2><a href="/([^"]+)">([^<]+)</a></h2>',
        html,
    )
    assert [label for _slug, label in headings] == TOWN_ORDER
    expected_hrefs = []
    for town in TOWN_ORDER:
        slug = catalog.town_page_slug(town)
        expected_hrefs.append("venues/luckenbach-texas" if slug == "luckenbach" else slug)
    assert [slug for slug, _label in headings] == expected_hrefs
    assert 'href="/gruene"' in html
    assert 'href="/venues/luckenbach-texas"' in html
    assert client.get("/gruene").status_code == 200
    assert client.get("/new-braunfels").status_code == 200

    chips = re.findall(r'<nav class="venue-town-nav".*?</nav>', html, re.S)[0]
    for town in TOWN_ORDER:
        assert f'href="#{catalog.town_slug(town)}"' in chips
        assert town in chips

    sections = store.public_venue_directory()
    assert [section["town"] for section in sections] == TOWN_ORDER
    for section in sections:
        block = unescape(_section_html(html, section["anchor"]))
        venue_label = "venue" if section["venue_count"] == 1 else "venues"
        show_label = "show" if section["show_count"] == 1 else "shows"
        assert (
            f'{section["venue_count"]} {venue_label} · {section["show_count"]} upcoming {show_label}'
            in block
        )


def test_venues_sorted_alphabetically_ignoring_the(client):
    html = client.get("/venues").text
    bandera = unescape(_section_html(html, "bandera"))
    music_html, market_html = bandera.split("Markets & shopping", 1)
    names = _venue_names(music_html)
    assert names == sorted(names, key=catalog.venue_sort_name)
    assert names.index("The Longhorn at Way Back Texas") < names.index("Wildhorse Saloon")
    assert names.index("First National Ice Haus") < names.index("The Longhorn at Way Back Texas")
    assert _venue_names(market_html) == ["Bandera Market Days"]
    assert "Bandera Market Days" not in music_html

    north = unescape(_section_html(html, "north-sa"))
    north_names = _venue_names(north)
    assert north_names == ["The Pearl", "Sam's Burger Joint"]

    boerne = unescape(_section_html(html, "boerne"))
    music = _venue_names(boerne.split("Markets & shopping", 1)[0])
    assert music == sorted(music, key=catalog.venue_sort_name)
    assert music[0] == "The Bevy Hotel"
    assert "Cave Without a Name" in music
    assert "The Dodging Duck Brewhaus" in music
    assert music.index("The Bevy Hotel") < music.index("Cave Without a Name")
    assert music.index("The Bevy Hotel") < music.index("Free Roam Brewing Company")
    assert music.index("Cave Without a Name") < music.index("The Dodging Duck Brewhaus")
    assert "402 River Rd, Boerne, TX 78006" in boerne
    assert "https://www.dodgingduck.com" in boerne


def test_markets_follow_music_rooms_in_town(client):
    html = client.get("/venues").text
    comfort = unescape(_section_html(html, "comfort"))
    assert "Markets & shopping" in comfort
    music_html, market_html = comfort.split("Markets & shopping", 1)
    music_names = _venue_names(music_html)
    market_names = _venue_names(market_html)
    assert music_names == [
        "Bending Branch Winery",
        "Cocky Rooster Bar",
        "Singing Water Vineyards",
    ]
    assert market_names == ["8th Street Market", "Shopping with Siobhain"]
    assert comfort.index("Singing Water Vineyards") < comfort.index("Markets & shopping")
    assert comfort.index("Markets & shopping") < comfort.index("8th Street Market")

    boerne = unescape(_section_html(html, "boerne"))
    assert "Markets & shopping" in boerne
    music_html, market_html = boerne.split("Markets & shopping", 1)
    assert "Boerne Market Days" not in music_html
    assert "Cibolo Farmers Market at Herff Farm" not in music_html
    assert "Boerne Farmers Market" not in music_html
    assert _venue_names(market_html) == [
        "Boerne Farmers Market",
        "Boerne Market Days",
        "Cibolo Farmers Market at Herff Farm",
    ]
    assert "The Pearl" not in market_html
    assert "33 Herff Rd, Boerne, TX 78006" in market_html
    assert "157 S Main St, Boerne, TX 78006" in market_html
    assert "https://www.cibolo.org/farmers-market" in market_html
    assert "https://www.boernefm.com" in market_html

    gruene = unescape(_section_html(html, "gruene-new-braunfels"))
    assert "Markets & shopping" in gruene
    gruene_music, gruene_markets = gruene.split("Markets & shopping", 1)
    assert "Gruene Market Days" not in gruene_music
    assert "New Braunfels Farmers Market" not in gruene_music
    assert _venue_names(gruene_markets) == ["Gruene Market Days", "New Braunfels Farmers Market"]
    assert "1720 Hunter Rd, New Braunfels, TX 78130" in gruene_markets
    assert "186 S Castell Ave, New Braunfels, TX 78130" in gruene_markets

    fredericksburg = unescape(_section_html(html, "fredericksburg"))
    assert "Markets & shopping" in fredericksburg
    fbg_music, fbg_markets = fredericksburg.split("Markets & shopping", 1)
    assert "Fredericksburg Trade Days" not in fbg_music
    assert _venue_names(fbg_markets) == ["Fredericksburg Trade Days"]
    assert "355 Sunday Farms Ln, Fredericksburg, TX 78624" in fbg_markets

    helotes = unescape(_section_html(html, "helotes"))
    assert "Markets & shopping" in helotes
    helotes_music, helotes_markets = helotes.split("Markets & shopping", 1)
    assert "Helotes MarketPlace" not in helotes_music
    assert _venue_names(helotes_markets) == ["Helotes MarketPlace"]
    assert "14392 Riggs Rd, Helotes, TX 78023" in helotes_markets

    bandera_markets = unescape(_section_html(html, "bandera")).split("Markets & shopping", 1)[1]
    assert "500 Main St, Bandera, TX 78003" in bandera_markets

    north = unescape(_section_html(html, "north-sa"))
    assert "Markets & shopping" not in north
    assert "The Pearl" in north


def test_no_upcoming_shows_listed_fallback(client):
    db.execute("DELETE FROM events WHERE venue = ?", ("Tapatio Springs Resort",))
    html = client.get("/venues").text
    visible = unescape(html)
    card = re.search(
        r'<article class="venue-row">\s*<div class="venue-copy">\s*<h3>Tapatio Springs Resort</h3>(.*?)</article>',
        visible,
        re.S,
    )
    assert card, "Tapatio Springs Resort card missing"
    assert "No upcoming shows listed" in card.group(1)
    assert "Next:" not in card.group(1)

    remaining = next(row for row in store.public_venue_rows() if row["venue"] == "Gruene Hall")
    assert remaining["next_show"]
    gruene = re.search(
        r'<article class="venue-row">\s*<div class="venue-copy">\s*<h3>(?:<a href="/venues/gruene-hall">)?Gruene Hall(?:</a>)?</h3>(.*?)</article>',
        html,
        re.S,
    )
    assert gruene
    assert remaining["next_show"]["title"] in unescape(gruene.group(1))
    assert remaining["next_show"]["pretty_date"] in unescape(gruene.group(1))
    assert f'href="{remaining["next_show"]["href"]}"' in gruene.group(1)
    assert remaining["next_show"]["href"].startswith("/event/")


def test_venues_jsonld_matches_page_order(client):
    html = client.get("/venues").text
    page_names = [unescape(name) for name in _venue_names(html)]
    blocks = _jsonld_blocks(html)
    item_list = next(block for block in blocks if block.get("@type") == "ItemList")
    jsonld_names = [entry["item"]["name"] for entry in item_list["itemListElement"]]
    assert page_names == jsonld_names
    assert len(page_names) == 39
    assert item_list["numberOfItems"] == 39
    assert "The Dodging Duck Brewhaus" in page_names
    description = seo.VENUES_DESCRIPTION.lower()
    assert "by town" in description
    assert 130 <= len(seo.VENUES_DESCRIPTION) <= 165
