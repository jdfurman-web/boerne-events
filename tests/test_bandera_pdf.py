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
ARKEY = "Arkey Blue's Silver Dollar"
LONGHORN = "The Longhorn at Way Back Texas"
ICE_HAUS = "First National Ice Haus"
WILDHORSE = "Wildhorse Saloon"
ELEVENTH = "11th Street Cowboy Bar"
FLYING_L = "Flying L Ranch Resort — Wild West Bar & Grill"
BANDERA_VENUES = (ELEVENTH, FLYING_L, ARKEY, LONGHORN, ICE_HAUS, WILDHORSE)
PDF_VENUES = (ARKEY, LONGHORN, ICE_HAUS, WILDHORSE, ELEVENTH)


def _pdf_bytes():
    return (FIX / "visit_bandera_weekly_guide.pdf").read_bytes()


def _index_html():
    return (FIX / "visit_bandera_weekly_calendar.html").read_text(encoding="utf-8")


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
        "venue": fields.get("venue") or ARKEY,
        "area": fields.get("area") or "Bandera",
        "group_name": fields.get("group_name") or "Bandera",
        "category": fields.get("category") or "Music",
        "act": fields.get("act") or "Bandera PDF Act",
        "time": fields.get("time") or "8pm",
        "ticket": fields.get("ticket") or scraper.VISIT_BANDERA_WEEKLY_URL,
        "source": fields.get("source") or scraper.VISIT_BANDERA_WEEKLY_URL,
        "price": fields.get("price") or "",
        "description": fields.get("description") or "Visit Bandera weekly guide",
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


def test_discover_visit_bandera_pdf_url_from_index_html():
    html = _index_html()
    url = scraper.discover_visit_bandera_pdf_url(html)
    assert url.startswith("https://cdn.saffire.com/files.ashx?")
    assert "rid=BanderaCountyCVB" in url
    assert "f=Dec_24-30,_2026.pdf" in url
    live_html = (
        '<a href="https://cdn.saffire.com/files.ashx?t=fg&amp;rid=BanderaCountyCVB'
        '&amp;f=Jan_1-7,_2027.pdf&amp;cb=ABC">Weekly Entertainment Guide</a>'
    )
    live_url = scraper.discover_visit_bandera_pdf_url(live_html)
    assert "files.ashx" in live_url
    assert live_url.endswith("f=Jan_1-7,_2027.pdf&cb=ABC")
    source = pathlib.Path(scraper.__file__).read_text(encoding="utf-8")
    assert "https://www.banderacowboycapital.com/p/events/weekly-calendar" in source
    assert "Dec_24-30,_2026.pdf" not in source


def test_discover_visit_bandera_pdf_url_missing_link_raises():
    try:
        scraper.discover_visit_bandera_pdf_url("<html><body>Weekly calendar coming soon</body></html>")
    except RuntimeError as exc:
        assert "PDF link missing" in str(exc)
    else:
        raise AssertionError("missing PDF link should fail")


def test_parse_weekly_pdf_grid_for_target_venues():
    rows = scraper.parse_visit_bandera_pdf(_pdf_bytes(), today=dt.date(2026, 12, 28))
    by_venue = {}
    for row in rows:
        by_venue.setdefault(row["venue"], []).append(row)
        assert row["area"] == "Bandera"
        assert row["category"] == "Music"
        assert row["source"] == scraper.VISIT_BANDERA_WEEKLY_URL
    for venue in PDF_VENUES:
        assert venue in by_venue, venue
        assert by_venue[venue], venue

    arkey = {(row["date"], row["act"], row["time"]) for row in by_venue[ARKEY]}
    assert ("2026-12-24", "KP'S Jam Session", "7:30pm") in arkey
    assert ("2026-12-25", "Easy Street", "8pm") in arkey
    assert ("2026-12-26", "Jam Session", "2pm") in arkey
    assert ("2026-12-26", "Arkey Blue & The Blue Cowboys", "8pm") in arkey
    assert ("2026-12-27", "Acoustic Jam Session", "3pm") in arkey
    assert ("2026-12-30", "Poor Boy Blue Music Tribute", "2:30pm") in arkey

    longhorn = {(row["date"], row["act"], row["time"]) for row in by_venue[LONGHORN]}
    assert ("2026-12-26", "Bob Stewart", "2pm") in longhorn
    assert ("2026-12-26", "Cory Weaver Band", "8pm") in longhorn
    assert ("2026-12-27", "Ricky Adams Band", "3pm") in longhorn

    ice = {(row["date"], row["act"]) for row in by_venue[ICE_HAUS]}
    assert ("2026-12-26", 'Claude Butch Morgan & Robert "Robar" Adams') in ice
    assert ("2026-12-27", "Listening Room w/JeriAlice") in ice
    assert ("2026-12-30", "Denny Graham") in ice

    wildhorse = {(row["date"], row["act"]) for row in by_venue[WILDHORSE]}
    assert ("2026-12-25", "Nite Owls") in wildhorse
    assert ("2026-12-26", "Wild Streak") in wildhorse
    assert ("2026-12-27", "Meyer Anderson") in wildhorse

    eleventh = {(row["date"], row["act"]) for row in by_venue[ELEVENTH]}
    assert ("2026-12-24", "Music Jam") in eleventh
    assert ("2026-12-26", "Meyer Anderson") in eleventh
    assert ("2026-12-30", "Scott Crofts Band") in eleventh
    assert scraper.match_visit_bandera_venue("Arkey Blue’s Silver Dollar\n308 Main St.") == ARKEY
    assert scraper.match_visit_bandera_venue("Longhorn at Way Back Texas\n1307 Main Street") == LONGHORN
    assert scraper.match_visit_bandera_venue("The First National Ice Haus\n317 Main Street") == ICE_HAUS
    assert scraper.match_visit_bandera_venue(
        "Hop on the Carriage at the\nTrail Boss Steak House\n313 11th Street, Bandera"
    ) == ""


def test_weekly_pdf_filters_bar_night_filler():
    rows = scraper.parse_visit_bandera_pdf(_pdf_bytes(), today=dt.date(2026, 12, 28))
    blob = " | ".join(row["act"] for row in rows).lower()
    for banned in (
        "karaoke", "krazzy kim", "poker", "hold'em", "hold’em", "bingo", "singo",
        "darts", "pool", "billiard", "9-ball", "9 ball", "trivia", "watch party",
        "steak night", "taco bar", "potluck", "open mic", "tournament",
        "christmas at 11th street",
    ):
        assert banned not in blob, banned
    cells = [
        "Taco Bar\n6:30pm\nKrazzy Kim\nKaraoke-6pm",
        "Texas Hold'Em\n4pm",
        "Poker\n6pm",
        "Bingo 5:30pm",
        "9-Ball Tournament\n7pm",
        "Trivia 7pm",
        "Spurs Watch Party",
        "Steak Night\nScott Crofts\nBand-6pm",
        "Open Mic\nw/ Kenny &\nJim-5-9pm",
        "Ladies Night\nKaraoke\nby Dava-8pm",
    ]
    parsed = []
    for cell in cells:
        parsed.extend(scraper.parse_bandera_pdf_cell(cell))
    acts = [act for act, _time in parsed]
    assert acts == ["Scott Crofts Band"]
    kept = scraper.parse_bandera_pdf_cell("Potluck Dinner\n2:30pm\nNite Owls\n7pm")
    assert kept == [("Nite Owls", "7pm")]


def test_eleventh_street_pdf_dedupes_against_direct_schedule():
    pdf_rows = scraper.parse_visit_bandera_pdf(_pdf_bytes(), today=dt.date(2026, 12, 28))
    html = (FIX / "11th_street_event_schedule.html").read_text(encoding="utf-8")
    direct = scraper.parse_11th_street(html)
    kept, skipped = scraper.merge_visit_bandera_pdf_rows(pdf_rows, direct)
    assert all(row["venue"] != ELEVENTH or row["source"] == scraper.VISIT_BANDERA_WEEKLY_URL for row in kept)
    # Current weekly PDF (Dec 24-30) does not overlap the ticketed Dec 31+ schedule.
    assert not skipped
    assert any(row["act"] == "Meyer Anderson" and row["venue"] == ELEVENTH for row in kept)

    overlapping_pdf = [
        scraper.event_row(
            "2026-12-31", ELEVENTH, "Bandera", "Music",
            "Junior Brown", "8pm", scraper.VISIT_BANDERA_WEEKLY_URL, scraper.VISIT_BANDERA_WEEKLY_URL,
        ),
        scraper.event_row(
            "2026-12-31", ELEVENTH, "Bandera", "Music",
            "Music Jam", "7pm", scraper.VISIT_BANDERA_WEEKLY_URL, scraper.VISIT_BANDERA_WEEKLY_URL,
        ),
        scraper.event_row(
            "2027-01-02", ELEVENTH, "Bandera", "Music",
            "Toman Bros.", "8pm", scraper.VISIT_BANDERA_WEEKLY_URL, scraper.VISIT_BANDERA_WEEKLY_URL,
        ),
        scraper.event_row(
            "2026-12-26", ELEVENTH, "Bandera", "Music",
            "Meyer Anderson", "", scraper.VISIT_BANDERA_WEEKLY_URL, scraper.VISIT_BANDERA_WEEKLY_URL,
        ),
        scraper.event_row(
            "2026-12-26", ARKEY, "Bandera", "Music",
            "Arkey Blue & The Blue Cowboys", "8pm",
            scraper.VISIT_BANDERA_WEEKLY_URL, scraper.VISIT_BANDERA_WEEKLY_URL,
        ),
    ]
    kept, skipped = scraper.merge_visit_bandera_pdf_rows(overlapping_pdf, direct)
    skipped_acts = {(row["date"], row["act"]) for row in skipped}
    kept_acts = {(row["date"], row["venue"], row["act"]) for row in kept}
    assert ("2026-12-31", "Junior Brown") in skipped_acts
    assert ("2026-12-31", "Music Jam") in skipped_acts
    assert ("2027-01-02", "Toman Bros.") in skipped_acts
    assert ("2026-12-26", ELEVENTH, "Meyer Anderson") in kept_acts
    assert ("2026-12-26", ARKEY, "Arkey Blue & The Blue Cowboys") in kept_acts
    assert scraper.eleventh_street_acts_overlap("Junior Brown", "Junior Brown")
    assert scraper.eleventh_street_acts_overlap("Toman Bros.", "Toman Bros. 45th Anniversary Celebration")
    assert scraper.eleventh_street_pdf_duplicates_direct(overlapping_pdf[0], direct)


def test_visit_bandera_soft_fail_on_missing_link_and_changed_layout():
    try:
        scraper.parse_visit_bandera_pdf(b"not-a-pdf")
    except RuntimeError as exc:
        assert "not a PDF" in str(exc)
    else:
        raise AssertionError("malformed PDF should fail")

    try:
        scraper.scrape_visit_bandera(html="<html><p>No guide this week</p></html>", pdf_bytes=_pdf_bytes())
    except RuntimeError as exc:
        assert "PDF link missing" in str(exc)
    else:
        raise AssertionError("missing index PDF link should fail")

    blank = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
    try:
        scraper.parse_visit_bandera_pdf(blank)
    except RuntimeError as exc:
        message = str(exc).lower()
        assert "pdf" in message
    else:
        raise AssertionError("changed PDF layout should fail")

    prev = {
        ARKEY: [{
            "date": "2026-12-28", "venue": ARKEY, "act": "Cached Arkey", "area": "Bandera",
            "category": "Music", "time": "8pm", "ticket": "", "source": "", "price": "",
        }]
    }
    rows, health = scraper.collect_visit_bandera_pdf(
        prev,
        {ARKEY: {"last_ok": "2026-12-27T06:00:00-06:00"}},
        "2026-12-28",
        "2027-02-16",
        "2026-12-28T06:00:00-06:00",
        existing_events=[{
            "date": "2026-12-31", "venue": ELEVENTH, "act": "Junior Brown",
            "source": scraper.ELEVENTH_STREET_URL, "ticket": "https://outhousetickets.com/x",
            "price": "Ticketed",
        }],
        scrape_fn=lambda: (_ for _ in ()).throw(RuntimeError("Visit Bandera weekly PDF layout changed")),
    )
    assert health[ARKEY]["status"] == "fallback"
    assert health[LONGHORN]["status"] == "error"
    assert health[ICE_HAUS]["status"] == "error"
    assert health[WILDHORSE]["status"] == "error"
    assert rows[0]["act"] == "Cached Arkey"
    assert ELEVENTH not in health

    live_rows, live_health = scraper.collect_visit_bandera_pdf(
        {},
        {},
        "2026-12-24",
        "2027-02-16",
        "2026-12-28T06:00:00-06:00",
        existing_events=[],
        scrape_fn=lambda: scraper.parse_visit_bandera_pdf(_pdf_bytes(), today=dt.date(2026, 12, 28)),
    )
    assert live_health[ARKEY]["status"] == "ok"
    assert live_health[ARKEY]["count"] == 6
    assert any(row["venue"] == ELEVENTH for row in live_rows)


def test_collect_records_pdf_error_without_dropping_other_jobs(monkeypatch):
    kept = [{
        "date": catalog.today_ct().isoformat(),
        "venue": "Gruene Hall",
        "area": "Gruene",
        "category": "Music",
        "act": "Kept Gruene Show",
        "time": "8pm",
        "ticket": "https://gruenehall.com/events/",
        "source": "https://gruenehall.com/events/",
        "price": "Free",
    }]

    monkeypatch.setattr(scraper, "scrape_gruene_hall", lambda: kept)
    monkeypatch.setattr(scraper, "scrape_ical_venue", lambda cfg: [])
    monkeypatch.setattr(scraper, "scrape_bevy", lambda: [])
    monkeypatch.setattr(scraper, "scrape_duck", lambda: [])
    monkeypatch.setattr(scraper, "scrape_comfort", lambda: [])
    monkeypatch.setattr(scraper, "scrape_bending_branch", lambda: [])
    monkeypatch.setattr(scraper, "scrape_pearl", lambda: [])
    monkeypatch.setattr(scraper, "scrape_longhorn", lambda: [])
    monkeypatch.setattr(scraper, "scrape_wildhorse", lambda: [])
    monkeypatch.setattr(scraper, "scrape_floores", lambda: [])
    monkeypatch.setattr(scraper, "scrape_sams", lambda: [])
    monkeypatch.setattr(scraper, "scrape_freeroam", lambda: [])
    monkeypatch.setattr(scraper, "scrape_siobhain", lambda: [])
    monkeypatch.setattr(scraper, "scrape_whitewater", lambda: [])
    monkeypatch.setattr(scraper, "scrape_tapatio", lambda: [])
    monkeypatch.setattr(scraper, "scrape_cave", lambda: [])
    monkeypatch.setattr(scraper, "scrape_market_days", lambda: [])
    monkeypatch.setattr(scraper, "scrape_11th_street", lambda: [])
    monkeypatch.setattr(scraper, "scrape_flying_l", lambda: [])
    monkeypatch.setattr(
        scraper,
        "scrape_visit_bandera",
        lambda: (_ for _ in ()).throw(RuntimeError("Visit Bandera weekly calendar PDF link missing")),
    )
    payload = scraper.collect(prev_events={}, prev_health={})
    assert any(event["act"] == "Kept Gruene Show" for event in payload["events"])
    assert payload["venue_health"][ARKEY]["status"] == "error"
    assert "PDF link missing" in (payload["venue_health"][ARKEY]["error"] or "")
    assert payload["venue_health"]["Gruene Hall"]["status"] == "ok"


def test_venues_and_bandera_page_include_pdf_rooms(client):
    parsed = scraper.parse_visit_bandera_pdf(_pdf_bytes(), today=dt.date(2026, 12, 28))
    today = catalog.today_ct().isoformat()
    inserted = []
    for index, row in enumerate(parsed):
        if row["date"] < today:
            continue
        inserted.append(_insert_event(
            slug=f"bandera-pdf-{index}",
            date=row["date"],
            venue=row["venue"],
            act=row["act"],
            time=row["time"],
        ))
    if not inserted:
        inserted.append(_insert_event(
            slug="bandera-pdf-arkey",
            date=today,
            venue=ARKEY,
            act="Arkey Blue & The Blue Cowboys",
        ))

    venues = client.get("/venues")
    assert venues.status_code == 200
    html = venues.text
    visible = unescape(html)
    blocks = _jsonld_blocks(html)
    item_list = next(block for block in blocks if block.get("@type") == "ItemList")
    by_name = {entry["item"]["name"]: entry["item"] for entry in item_list["itemListElement"]}
    expected = {
        ELEVENTH: ("307 11th St", "307 11th St, Bandera, TX 78003"),
        FLYING_L: ("566 Flying L Drive", "566 Flying L Drive, Bandera, TX 78003"),
        ARKEY: ("308 Main St", "308 Main St, Bandera, TX 78003"),
        LONGHORN: ("1307 Main St", "1307 Main St, Bandera, TX 78003"),
        ICE_HAUS: ("317 Main St", "317 Main St, Bandera, TX 78003"),
        WILDHORSE: ("134 River Bend Rd", "134 River Bend Rd, Bandera, TX 78003"),
    }
    for name, (street, address) in expected.items():
        assert name in visible
        assert address in visible
        assert "Google Maps" in visible
        assert "Apple Maps" in visible
        assert "Waze" in visible
        item = by_name[name]
        raw_type = item["@type"]
        types = raw_type if isinstance(raw_type, list) else [raw_type]
        assert "MusicVenue" in types
        postal = item["address"]
        assert postal["@type"] == "PostalAddress"
        assert postal["streetAddress"] == street
        assert postal["addressLocality"] == "Bandera"
        assert postal["addressRegion"] == "TX"
        assert postal["postalCode"] == "78003"
        assert store.venue_record(name)["website"].startswith("http")

    page = client.get("/bandera")
    assert page.status_code == 200
    bandera_html = unescape(page.text)
    intro = seo.town_page("bandera")["intro"]
    assert intro in bandera_html
    assert "Arkey Blue's Silver Dollar" in intro
    assert "honky-tonk" in intro.lower()
    for event in inserted:
        if catalog.town_for(event) == "Bandera":
            assert event["act"] in bandera_html
    event_page = client.get(f"/event/{inserted[0]['slug']}")
    assert event_page.status_code == 200
    assert 'href="/bandera"' in event_page.text
    llms = client.get("/llms.txt")
    assert "Arkey Blue's Silver Dollar" in llms.text
    assert "/bandera" in llms.text
