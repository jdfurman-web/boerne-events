import json
from html import unescape
from pathlib import Path

import artists
import catalog
import db
import seo
import store


SEED_PATH = Path(__file__).resolve().parents[1] / "data" / "artists.json"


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
        "venue": fields.get("venue") or "Gruene Hall",
        "area": fields.get("area") or "Gruene",
        "group_name": fields.get("group_name") or "Gruene / New Braunfels",
        "category": fields.get("category") or "Music",
        "act": fields["act"],
        "time": fields.get("time") or "8pm",
        "ticket": fields.get("ticket") or "https://example.com/tickets",
        "source": fields.get("source") or "https://example.com/calendar",
        "price": fields.get("price") or "$15",
        "description": fields.get("description") or "Artist fixture",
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


def test_seed_includes_two_ton_tuesday_alias():
    payload = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    two_tons = next(entry for entry in payload if entry["name"] == "Two Tons of Steel")
    assert "Two Ton Tuesday Holiday Show" in two_tons["aliases"]
    assert two_tons["local"] is True


def test_two_ton_tuesday_matches_two_tons_of_steel():
    matched = artists.match_title("Two Ton Tuesday Holiday Show")
    assert [artist["name"] for artist in matched] == ["Two Tons of Steel"]


def test_tribute_titles_do_not_attach_the_honored_artist():
    assert [artist["name"] for artist in artists.match_title("Walt Wilkins")] == ["Walt Wilkins"]
    assert artists.match_event({"act": "Walt Wilkins"})[0]["name"] == "Walt Wilkins"
    for title in (
        "Tribute to Walt Wilkins",
        "A Tribute to Walt Wilkins",
        "Songs of Walt Wilkins",
        "Music of Walt Wilkins",
        "Salute to Walt Wilkins",
        "Celebrating the Music of Walt Wilkins",
        "Walt Wilkins Tribute",
    ):
        assert artists.match_title(title) == [], title
        assert artists.match_event({"act": title}) == [], title
    played = artists.match_title("Walt Wilkins plays songs of Townes Van Zandt")
    assert [artist["name"] for artist in played] == ["Walt Wilkins"]
    assert all(artist["name"] != "Townes Van Zandt" for artist in played)
    performed = artists.match_event({"act": "Walt Wilkins performs songs of Townes Van Zandt"})
    assert [artist["name"] for artist in performed] == ["Walt Wilkins"]
    sung = artists.match_title("Walt Wilkins sings songs of Townes Van Zandt")
    assert [artist["name"] for artist in sung] == ["Walt Wilkins"]


def test_multi_artist_titles_keep_title_order_and_dedupe():
    nye = artists.match_title("New Year’s Eve with Johnny Nicholas & the Cool Drivers and Joel Savoy")
    assert [artist["name"] for artist in nye] == [
        "Johnny Nicholas & the Cool Drivers",
        "Joel Savoy",
    ]
    duo = artists.match_title("Terri Hendrix with Lloyd Maines")
    assert [artist["name"] for artist in duo] == ["Terri Hendrix", "Lloyd Maines"]
    again = artists.match_title("Terri Hendrix with Lloyd Maines and Terri Hendrix")
    assert [artist["name"] for artist in again] == ["Terri Hendrix", "Lloyd Maines"]


def test_no_false_positive_inside_another_word():
    assert artists.match_title("Finkelstein Night") == []
    assert artists.match_title("Thinking of You Revue") == []
    assert artists.match_title("Texas Hold 'Em @Cocky Rooster") == []
    assert [artist["name"] for artist in artists.match_title("Fink")] == ["Fink"]
    assert [artist["name"] for artist in artists.match_title("The Texases")] == ["The Texases"]


def test_curly_quote_ampersand_and_accent_normalization():
    curly = artists.match_title("New Year’s Eve Countdown with Pat Green")
    straight = artists.match_title("New Year's Eve Countdown with Pat Green")
    assert [artist["name"] for artist in curly] == ["Pat Green"]
    assert [artist["name"] for artist in straight] == ["Pat Green"]

    amp = artists.match_title("Pecos & The Rooftops")
    spelled = artists.match_title("Pecos and The Rooftops")
    assert [artist["name"] for artist in amp] == ["Pecos & The Rooftops"]
    assert [artist["name"] for artist in spelled] == ["Pecos & The Rooftops"]

    accented = artists.match_title("Matt Kirk and The Güeyfarers")
    plain = artists.match_title("Matt Kirk and The Gueyfarers")
    hyphen = artists.match_title("52nd Annual Hug-In & Valentine's Ball w/Dale Watson & His Lonestars")
    assert [artist["name"] for artist in accented] == ["Matt Kirk and The Güeyfarers"]
    assert [artist["name"] for artist in plain] == ["Matt Kirk and The Güeyfarers"]
    assert [artist["name"] for artist in hyphen] == ["Dale Watson"]


def test_null_links_are_skipped():
    pecos = artists.artist_by_slug("pecos-the-rooftops")
    assert pecos is not None
    assert pecos["website"] == ""
    assert pecos["instagram"] == ""
    kinds = [link["kind"] for link in pecos["ui_links"]]
    assert "website" not in kinds
    assert "instagram" not in kinds
    assert "facebook" in kinds
    assert "spotify" in kinds
    performer = artists.performer_jsonld([pecos], base_url="https://hillcountrybeat.com")
    assert performer["@type"] == "MusicGroup"
    assert performer["url"] == "https://hillcountrybeat.com/artists/pecos-the-rooftops"
    assert performer["sameAs"] == [pecos["facebook"], pecos["spotify"]]
    assert None not in performer["sameAs"]
    assert "" not in performer["sameAs"]

    hidden = dict(pecos)
    hidden["visible"] = False
    hidden_performer = artists.performer_jsonld([hidden], base_url="https://hillcountrybeat.com")
    assert hidden_performer["name"] == pecos["name"]
    assert "url" not in hidden_performer
    assert "sameAs" not in hidden_performer


def test_missing_and_empty_artists_file(tmp_path, monkeypatch):
    missing = tmp_path / "missing-artists.json"
    monkeypatch.setattr(artists, "ARTISTS_PATH", missing)
    artists.reset_cache()
    assert artists.all_artists() == []
    assert artists.match_title("Two Ton Tuesday Holiday Show") == []
    empty = tmp_path / "empty-artists.json"
    empty.write_text("", encoding="utf-8")
    monkeypatch.setattr(artists, "ARTISTS_PATH", empty)
    artists.reset_cache()
    assert artists.all_artists() == []
    artists.reset_cache()
    monkeypatch.undo()
    artists.reset_cache()
    assert artists.artist_by_slug("two-tons-of-steel")


def test_unknown_and_snapshot_fields_are_ignored(tmp_path, monkeypatch):
    path = tmp_path / "artists.json"
    path.write_text(json.dumps([{
        "name": "Sample Band",
        "aliases": ["Sample Band"],
        "slug": "sample-band",
        "group": "B",
        "local": True,
        "website": None,
        "instagram": "",
        "facebook": "https://www.facebook.com/sampleband",
        "spotify": None,
        "x": None,
        "youtube": None,
        "upcoming_shows": 99,
        "venues": ["Somewhere"],
        "notes": "snapshot only",
        "extra_field": "ignore me",
        "kind": "Person",
    }]), encoding="utf-8")
    monkeypatch.setattr(artists, "ARTISTS_PATH", path)
    artists.reset_cache()
    loaded = artists.all_artists()
    assert len(loaded) == 1
    assert loaded[0]["schema_type"] == "Person"
    assert "upcoming_shows" not in loaded[0]
    assert loaded[0]["ui_links"] == [{
        "kind": "facebook",
        "url": "https://www.facebook.com/sampleband",
        "label": "Sample Band on Facebook",
    }]
    artists.reset_cache()
    monkeypatch.undo()
    artists.reset_cache()


def test_jsonld_performer_output_for_matched_and_unmatched_events(client):
    two_tons = _insert_event(slug="artist-two-tons", act="Two Ton Tuesday Holiday Show")
    page = client.get("/event/artist-two-tons")
    assert page.status_code == 200
    html = page.text
    assert "Artist links" in html
    assert "Local" in html
    assert 'aria-label="Two Tons of Steel website"' in html
    assert 'target="_blank"' in html
    assert 'rel="noopener"' in html
    event_ld = next(block for block in _jsonld_blocks(html) if block.get("@type") in {"MusicEvent", "Event"})
    performer = event_ld["performer"]
    assert performer["@type"] == "MusicGroup"
    assert performer["name"] == "Two Tons of Steel"
    assert performer["url"] == "http://testserver/artists/two-tons-of-steel"
    assert "https://www.twotons.com/" in performer["sameAs"]
    assert "https://www.instagram.com/twotonsofsteel/" in performer["sameAs"]
    assert "https://www.facebook.com/twotonsofsteel/" in performer["sameAs"]
    assert "https://open.spotify.com/artist/7vMYkVWF0e3m7uRuTwqIfD" in performer["sameAs"]
    assert two_tons["act"]

    multi = _insert_event(
        slug="artist-multi",
        act="New Year's Eve with Johnny Nicholas & the Cool Drivers and Joel Savoy",
        venue="Hill Top Cafe",
        area="Fredericksburg",
        group_name="Fredericksburg",
    )
    multi_ld = next(
        block for block in _jsonld_blocks(client.get("/event/artist-multi").text)
        if block.get("@type") in {"MusicEvent", "Event"}
    )
    assert isinstance(multi_ld["performer"], list)
    assert [item["name"] for item in multi_ld["performer"]] == [
        "Johnny Nicholas & the Cool Drivers",
        "Joel Savoy",
    ]
    assert multi["act"]

    unmatched = _insert_event(slug="artist-unmatched", act="Unlisted Porch Trio")
    unmatched_page = client.get("/event/artist-unmatched")
    unmatched_html = unmatched_page.text
    assert "Artist links" not in unmatched_html
    unmatched_ld = next(
        block for block in _jsonld_blocks(unmatched_html)
        if block.get("@type") in {"MusicEvent", "Event"}
    )
    assert "performer" not in unmatched_ld
    assert unmatched_ld["name"] == unmatched["act"]
    assert unmatched_ld["organizer"]["name"] == unmatched["venue"]


def test_homepage_card_links_and_unmatched_layout(client):
    home = client.get("/?q=Two+Ton+Tuesday")
    assert home.status_code == 200
    html = home.text
    if "Two Ton Tuesday Holiday Show" in html:
        assert "Artist links" in html
        assert "Two Tons of Steel" in html
        assert 'class="local-badge"' in html
    unmatched = client.get("/?q=Texas+Hold")
    assert unmatched.status_code == 200
    # Unmatched cards keep the original structure and do not grow an empty artist row.
    if "Texas Hold" in unmatched.text:
        assert "Artist links" not in unmatched.text.split("Texas Hold", 1)[1][:800]


def test_artists_page_seo_sitemap_and_live_counts(client):
    _insert_event(slug="visible-two-tons", act="Two Tons of Steel")
    _insert_event(slug="visible-lloyd-maines", act="Lloyd Maines")
    _insert_event(slug="visible-malpass", act="The Malpass Brothers")
    _insert_event(slug="visible-mario-flores", act="Mario Flores")
    _insert_event(slug="visible-texases", act="The Texases")
    _insert_event(slug="visible-tyce-delk", act="Tyce Delk")
    artists.reset_match_memo()
    response = client.get("/artists")
    assert response.status_code == 200
    html = response.text
    visible = unescape(html)
    assert seo.ARTISTS_TITLE in unescape(html)
    assert seo.ARTISTS_DESCRIPTION in html
    assert "<h1>Texas Hill Country artists and headliners</h1>" in visible
    assert "Local artists" in visible
    assert "Headliners" in visible
    blocks = _jsonld_blocks(html)
    item_list = next(block for block in blocks if block.get("@type") == "ItemList")
    visible_artists = artists.visible_artists()
    assert item_list["numberOfItems"] == len(visible_artists)
    assert item_list["numberOfItems"] <= len(artists.all_artists())
    caleb = artists.artist_by_slug("caleb-jolley")
    assert caleb is not None
    assert caleb["local"] is True
    assert caleb["group"] == "B"
    assert caleb["website"] == "https://www.gigsalad.com/caleb_jolley_brunswick"
    assert caleb["facebook"] == "https://www.facebook.com/profile.php?id=100023491400505"
    assert [artist["name"] for artist in artists.match_title("Caleb Jolley")] == ["Caleb Jolley"]
    assert [artist["name"] for artist in artists.match_title("Caleb Jolly")] == ["Caleb Jolley"]
    if artists.artist_is_visible("caleb-jolley"):
        assert "Caleb Jolley" in visible
    else:
        assert "Caleb Jolley" not in visible
        assert 'href="/artists/caleb-jolley"' not in html
    names = [entry["name"] for entry in item_list["itemListElement"]]
    assert names[0] in {artist["name"] for artist in visible_artists if artist["group"] == "B"}
    headliners = [artist["name"] for artist in artists.directory_sections([])["headliners"]]
    assert headliners == sorted(headliners, key=catalog.venue_sort_name)
    assert "The Malpass Brothers" in headliners
    assert headliners.index("Lloyd Maines") < headliners.index("The Malpass Brothers")
    assert headliners.index("The Malpass Brothers") < headliners.index("Mario Flores")
    assert headliners.index("The Texases") < headliners.index("Tyce Delk")

    two_tons = artists.directory_sections(store.upcoming_events())
    local_row = next(row for row in two_tons["locals"] if row["slug"] == "two-tons-of-steel")
    live = artists.events_for_artist(store.upcoming_events(), "two-tons-of-steel")
    assert local_row["show_count"] == len(live)
    if live:
        assert local_row["next_show"]["title"]
        assert f'href="/event/{live[0]["slug"]}"' in html

    listing = client.get("/artists/two-tons-of-steel")
    assert listing.status_code == 200
    if live:
        assert live[0]["act"] in listing.text
    missing = client.get("/artists/not-a-real-artist")
    assert missing.status_code == 404

    sitemap = client.get("/sitemap.xml").text
    assert "/artists</loc>" in sitemap
    if artists.artist_is_visible("two-tons-of-steel"):
        assert "/artists/two-tons-of-steel</loc>" in sitemap
    if not artists.artist_is_visible("caleb-jolley"):
        assert "/artists/caleb-jolley</loc>" not in sitemap
    llms = client.get("/llms.txt").text
    assert "/artists" in llms
    home = client.get("/").text
    assert 'href="/artists"' in home


def test_facebook_query_string_urls_escape_in_html_and_jsonld(client):
    facebook = "https://www.facebook.com/profile.php?id=100023491400505"
    event = _insert_event(
        slug="artist-caleb-jolley",
        act="Caleb Jolly",
        venue="The Bevy Hotel",
        area="Boerne",
        group_name="Boerne",
    )
    artists.reset_match_memo()
    artists_html = client.get("/artists").text
    assert 'href="https://www.facebook.com/profile.php?id=100023491400505"' in artists_html
    assert 'aria-label="Caleb Jolley on Facebook"' in artists_html
    artists_ld = next(
        block for block in _jsonld_blocks(artists_html) if block.get("@type") == "ItemList"
    )
    caleb_item = next(entry["item"] for entry in artists_ld["itemListElement"] if entry["name"] == "Caleb Jolley")
    assert facebook in (caleb_item.get("sameAs") or [])
    raw_scripts = []
    rest = artists_html
    while 'application/ld+json">' in rest:
        rest = rest.split('application/ld+json">', 1)[1]
        raw, rest = rest.split("</script>", 1)
        raw_scripts.append(raw)
    artists_script = next(raw for raw in raw_scripts if "Caleb Jolley" in raw)
    assert "profile.php?id=100023491400505" in artists_script
    assert "</script>" not in artists_script

    page = client.get("/event/artist-caleb-jolley")
    assert page.status_code == 200
    html = page.text
    assert 'href="https://www.facebook.com/profile.php?id=100023491400505"' in html
    assert 'aria-label="Caleb Jolley on Facebook"' in html
    event_ld = next(block for block in _jsonld_blocks(html) if block.get("@type") in {"MusicEvent", "Event"})
    performer = event_ld["performer"]
    assert performer["name"] == "Caleb Jolley"
    assert performer["url"] == "http://testserver/artists/caleb-jolley"
    assert facebook in performer["sameAs"]
    event_scripts = []
    rest = html
    while 'application/ld+json">' in rest:
        rest = rest.split('application/ld+json">', 1)[1]
        raw, rest = rest.split("</script>", 1)
        event_scripts.append(raw)
    event_script = next(raw for raw in event_scripts if "Caleb Jolley" in raw)
    # json_for_script escapes raw ampersands, while ? stays readable in the URL.
    assert "profile.php?id=100023491400505" in event_script
    assert event["act"] == "Caleb Jolly"

    _insert_event(slug="visible-carson-jeffrey", act="Carson Jeffrey")
    artists.reset_match_memo()
    carson = artists.artist_by_slug("carson-jeffrey")
    assert carson["facebook"] == "https://www.facebook.com/profile.php?id=100057953534070"
    listing = client.get("/artists/carson-jeffrey")
    assert listing.status_code == 200
    assert 'href="https://www.facebook.com/profile.php?id=100057953534070"' in listing.text
