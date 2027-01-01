import datetime as dt

import catalog


MONDAY = dt.date(2026, 12, 28)
FRIDAY = dt.date(2027, 1, 1)
SATURDAY = dt.date(2027, 1, 2)
SUNDAY = dt.date(2027, 1, 3)
WEDNESDAY = dt.date(2026, 12, 30)


def _event(**overrides):
    event = {
        "slug": overrides.get("slug") or overrides.get("act") or "event",
        "date": FRIDAY.isoformat(),
        "act": "Named Act",
        "title": "",
        "venue": "Neighborhood Hall",
        "area": "Boerne",
        "group": "Boerne",
        "category": "Music",
        "ticket": "",
        "featured": False,
    }
    event.update(overrides)
    if "slug" not in overrides:
        event["slug"] = catalog.slugify(f"{event['date']}-{event['venue']}-{event['act']}")
    return event


def test_spotlight_filler_matches_bar_night_titles():
    filler_acts = [
        "Spurs Watch Party",
        "Sunday Watch Parties",
        "Dart Tournament",
        "Darts Night",
        "Texas Hold'em",
        "Texas Hold 'Em @Cocky Rooster",
        "Hold'em Night",
        "Poker Night",
        "Karaoke Night",
        "Trivia Night",
        "Bingo",
        "Open Mic",
        "Open-Mic Night",
        "Pool Tournament",
        "8-ball Tournament",
        "9 ball Night",
        "Billiards Tournament",
        "Cornhole Tournament",
    ]
    for act in filler_acts:
        assert catalog._is_spotlight_filler(_event(act=act)), act


def test_pickers_circle_is_spotlight_filler_at_every_venue():
    pickers = _event(
        act="Hayden Whittington",
        venue="Luckenbach Texas",
        area="Luckenbach",
        group="Luckenbach",
        description="Acoustic Pickers Circle",
    )
    typo = _event(
        act="Sally Cowan",
        venue="Luckenbach Texas",
        description="Acoustic Picckers Circle",
    )
    dancehall = _event(
        act="Quincy Harper",
        venue="Luckenbach Texas",
        description="Live In the Luckenbach Dancehall (In Door Show)",
    )
    albert = _event(
        act="Rawlyn Richter Open Pickers Circle",
        venue="Albert Dance Hall",
        area="Albert · near Fredericksburg",
        group="Fredericksburg",
    )
    assert catalog._is_pickers_circle(pickers)
    assert catalog._is_spotlight_filler(pickers)
    assert catalog._is_spotlight_filler(typo)
    assert not catalog._is_spotlight_filler(dancehall)
    assert catalog._is_pickers_circle(albert)
    assert catalog._is_spotlight_filler(albert)

    today = MONDAY
    upcoming = [
        _event(
            slug="pickers",
            date=FRIDAY.isoformat(),
            act="Hayden Whittington",
            venue="Luckenbach Texas",
            description="Acoustic Pickers Circle",
        ),
        _event(
            slug="albert-pickers",
            date=FRIDAY.isoformat(),
            act="Rawlyn Richter Open Pickers Circle",
            venue="Albert Dance Hall",
        ),
        _event(slug="music-a", date=FRIDAY.isoformat(), act="Hank Billings", venue="Free Roam Brewing Company"),
        _event(slug="music-b", date=SATURDAY.isoformat(), act="Pat Green", venue="Gruene Hall", ticket="https://example.com/pat"),
        _event(slug="music-c", date=SATURDAY.isoformat(), act="Jamie Lin", venue="Krause's Cafe"),
    ]
    picks = catalog.weekend_spotlight(upcoming, [], today=today, limit=3)
    slugs = {event["slug"] for event in picks}
    assert "pickers" not in slugs
    assert "albert-pickers" not in slugs
    assert slugs == {"music-a", "music-b", "music-c"}


def test_generic_duck_titles_are_spotlight_filler_unless_performer_named():
    live_at = _event(
        act="Live at The Duck",
        venue="The Dodging Duck Brewhaus",
    )
    live_music = _event(
        act="Live Music at The Dodging Duck Brewhaus",
        venue="The Dodging Duck Brewhaus",
    )
    named = _event(
        act="Pat Green Live at The Duck",
        venue="The Dodging Duck Brewhaus",
    )
    lunch = _event(
        act="Weekend Lunch Tunes at The Duck",
        venue="The Dodging Duck Brewhaus",
    )
    assert catalog._is_generic_duck_title(live_at)
    assert catalog._is_spotlight_filler(live_at)
    assert catalog._is_spotlight_filler(live_music)
    assert not catalog._is_generic_duck_title(named)
    assert not catalog._is_spotlight_filler(named)
    assert not catalog._is_spotlight_filler(lunch)

    today = MONDAY
    upcoming = [
        _event(
            slug="duck-generic",
            date=FRIDAY.isoformat(),
            act="Live at The Duck",
            venue="The Dodging Duck Brewhaus",
        ),
        _event(
            slug="duck-boernelife",
            date=SATURDAY.isoformat(),
            act="Live Music at The Dodging Duck Brewhaus",
            venue="The Dodging Duck Brewhaus",
        ),
        _event(slug="music-a", date=FRIDAY.isoformat(), act="Hank Billings", venue="Free Roam Brewing Company"),
        _event(slug="music-b", date=SATURDAY.isoformat(), act="Pat Green", venue="Gruene Hall", ticket="https://example.com/pat"),
        _event(slug="music-c", date=SATURDAY.isoformat(), act="Jamie Lin", venue="Krause's Cafe"),
    ]
    picks = catalog.weekend_spotlight(upcoming, [], today=today, limit=3)
    slugs = {event["slug"] for event in picks}
    assert "duck-generic" not in slugs
    assert "duck-boernelife" not in slugs
    assert slugs == {"music-a", "music-b", "music-c"}

    named_show = _event(
        slug="duck-named",
        date=FRIDAY.isoformat(),
        act="Pat Green Live at The Duck",
        venue="The Dodging Duck Brewhaus",
    )
    named_picks = catalog.weekend_spotlight(
        [named_show, upcoming[2], upcoming[3]],
        [],
        today=today,
        limit=3,
    )
    assert "duck-named" in {event["slug"] for event in named_picks}


def test_karaoke_in_description_does_not_drop_a_real_show():
    show = _event(
        slug="ticketed-show",
        date=FRIDAY.isoformat(),
        act="Pat Green",
        venue="Gruene Hall",
        ticket="https://example.com/pat",
        description="Doors at 7. No karaoke before the concert.",
    )
    assert "karaoke" in show["description"].lower()
    assert not catalog._is_spotlight_filler(show)
    today = MONDAY
    upcoming = [
        show,
        _event(slug="music-b", date=SATURDAY.isoformat(), act="Jamie Lin", venue="Krause's Cafe"),
        _event(slug="music-c", date=SATURDAY.isoformat(), act="Hank Billings", venue="Free Roam Brewing Company"),
    ]
    picks = catalog.weekend_spotlight(upcoming, [], today=today, limit=3)
    assert "ticketed-show" in {event["slug"] for event in picks}


def test_spotlight_filler_keeps_benign_band_names():
    keep_acts = [
        "The Dartmouth Brothers",
        "Hold Steady Tribute",
        "Standard Issue",
        "The Pool Players",
        "Mic Check Band",
        "Watchmen",
        "Ballroom Kings",
        "Pat Green",
        "Saturday Live Music- Hank Billings",
        "Spurs Night with Live Music by Bad Habit",
    ]
    for act in keep_acts:
        assert not catalog._is_spotlight_filler(_event(act=act)), act


def test_featured_filler_bypasses_auto_exclusion():
    today = MONDAY
    karaoke = _event(
        slug="karaoke",
        date=FRIDAY.isoformat(),
        act="Karaoke Night",
        venue="Cocky Rooster Bar",
        featured=True,
    )
    music = [
        _event(slug="fri-a", date=FRIDAY.isoformat(), act="Hank Billings", venue="Free Roam Brewing Company"),
        _event(slug="sat-b", date=SATURDAY.isoformat(), act="Pat Green", venue="Gruene Hall", ticket="https://example.com/pat"),
        _event(slug="sat-c", date=SATURDAY.isoformat(), act="Jamie Lin", venue="Krause's Cafe"),
    ]
    picks = catalog.weekend_spotlight([karaoke, *music], [karaoke], today=today, limit=3)
    slugs = [event["slug"] for event in picks]
    assert slugs[0] == "karaoke"
    assert "karaoke" in slugs
    karaoke_auto = dict(karaoke, featured=False)
    auto = catalog.weekend_spotlight([karaoke_auto, *music], [], today=today, limit=3)
    assert "karaoke" not in [event["slug"] for event in auto]


def test_auto_spotlight_excludes_filler_unless_featured():
    today = MONDAY
    upcoming = [
        _event(slug="watch", date=FRIDAY.isoformat(), act="Watch Party", venue="The Pearl"),
        _event(slug="darts", date=FRIDAY.isoformat(), act="Dart tournament @Cocky Rooster", venue="Cocky Rooster Bar"),
        _event(slug="poker", date=SATURDAY.isoformat(), act="Texas Hold 'Em", venue="Cocky Rooster Bar"),
        _event(slug="karaoke", date=SATURDAY.isoformat(), act="Karaoke Night", venue="Krause's Cafe"),
        _event(slug="trivia", date=FRIDAY.isoformat(), act="Trivia Night", venue="The Bevy Hotel"),
        _event(slug="bingo", date=SATURDAY.isoformat(), act="Bingo Night", venue="Brauntex Theatre"),
        _event(slug="open-mic", date=FRIDAY.isoformat(), act="Open Mic Night", venue="Tapatio Springs Resort"),
        _event(slug="pool", date=SATURDAY.isoformat(), act="Pool Tournament", venue="Sam's Burger Joint"),
        _event(slug="music-a", date=FRIDAY.isoformat(), act="Hank Billings", venue="Free Roam Brewing Company"),
        _event(slug="music-b", date=SATURDAY.isoformat(), act="Pat Green", venue="Gruene Hall", ticket="https://example.com/pat"),
        _event(slug="music-c", date=SATURDAY.isoformat(), act="Jamie Lin", venue="Singing Water Vineyards"),
    ]
    picks = catalog.weekend_spotlight(upcoming, [], today=today, limit=3)
    slugs = {event["slug"] for event in picks}
    assert slugs == {"music-a", "music-b", "music-c"}


def test_spotlight_weekend_bounds_are_friday_saturday():
    assert catalog.spotlight_weekend_bounds(MONDAY) == (FRIDAY, SATURDAY)
    assert catalog.spotlight_weekend_bounds(FRIDAY) == (FRIDAY, SATURDAY)
    assert catalog.spotlight_weekend_bounds(SATURDAY) == (SATURDAY, SATURDAY)
    assert catalog.spotlight_weekend_bounds(SUNDAY) == (dt.date(2027, 1, 8), dt.date(2027, 1, 9))
    # General This Weekend chip stays Saturday–Sunday.
    assert catalog.weekend_bounds(MONDAY) == (SATURDAY, SUNDAY)
    assert catalog.weekend_bounds(SUNDAY) == (SUNDAY, SUNDAY)


def test_this_weekend_filter_chip_still_saturday_sunday():
    events = [
        _event(slug="fri", date=FRIDAY.isoformat(), act="Friday Show", venue="Gruene Hall"),
        _event(slug="sat", date=SATURDAY.isoformat(), act="Saturday Show", venue="Krause's Cafe"),
        _event(slug="sun", date=SUNDAY.isoformat(), act="Sunday Show", venue="Sam's Burger Joint"),
    ]
    weekend = catalog.filter_events(events, when="weekend", today=MONDAY)
    assert [event["slug"] for event in weekend] == ["sat", "sun"]
    friday_only = catalog.filter_events(events, when="weekend", today=FRIDAY)
    assert [event["slug"] for event in friday_only] == ["sat", "sun"]


def test_spotlight_primary_window_includes_friday_excludes_sunday():
    today = MONDAY
    upcoming = [
        _event(slug="fri", date=FRIDAY.isoformat(), act="Friday Headliner", venue="Gruene Hall", ticket="https://example.com/fri"),
        _event(slug="sat", date=SATURDAY.isoformat(), act="Saturday Headliner", venue="Krause's Cafe", ticket="https://example.com/sat"),
        _event(slug="sat-2", date=SATURDAY.isoformat(), act="Saturday Night Band", venue="Sam's Burger Joint", ticket="https://example.com/sat2"),
        _event(slug="sun", date=SUNDAY.isoformat(), act="Sunday Headliner", venue="John T. Floore's Country Store", ticket="https://example.com/sun"),
    ]
    picks = catalog.weekend_spotlight(upcoming, [], today=today, limit=3)
    slugs = [event["slug"] for event in picks]
    assert slugs == ["fri", "sat", "sat-2"]
    assert "sun" not in slugs


def test_spotlight_falls_back_when_friday_saturday_pool_is_short():
    today = MONDAY
    upcoming = [
        _event(slug="fri", date=FRIDAY.isoformat(), act="Friday Headliner", venue="Gruene Hall"),
        _event(slug="wed", date=WEDNESDAY.isoformat(), act="Midweek Named Act", venue="Krause's Cafe"),
        _event(slug="sun", date=SUNDAY.isoformat(), act="Sunday Named Act", venue="Sam's Burger Joint"),
        _event(slug="filler-sat", date=SATURDAY.isoformat(), act="Karaoke Night", venue="Cocky Rooster Bar"),
    ]
    picks = catalog.weekend_spotlight(upcoming, [], today=today, limit=3)
    slugs = [event["slug"] for event in picks]
    assert "fri" in slugs
    assert "wed" in slugs
    assert "sun" in slugs
    assert "filler-sat" not in slugs
    assert len(picks) == 3


def test_free_roam_slot_reserved_after_featured_picks():
    today = MONDAY
    featured = [
        _event(slug="feat-1", date=SATURDAY.isoformat(), act="Pat Green", venue="Gruene Hall", featured=True, ticket="https://example.com/pat"),
    ]
    upcoming = featured + [
        _event(slug="floores", date=FRIDAY.isoformat(), act="Cody Canada", venue="John T. Floore's Country Store", ticket="https://example.com/cody"),
        _event(slug="krause", date=SATURDAY.isoformat(), act="Jamie Lin", venue="Krause's Cafe"),
        _event(slug="roam-later", date=SATURDAY.isoformat(), act="Saturday Live Music- Hank Billings", venue="Free Roam Brewing Company"),
        _event(slug="roam-soon", date=WEDNESDAY.isoformat(), act="Wednesday Live Music- Kyle Reed", venue="Free Roam Brewing"),
    ]
    picks = catalog.weekend_spotlight(upcoming, featured, today=today, limit=3)
    slugs = [event["slug"] for event in picks]
    assert slugs[0] == "feat-1"
    assert slugs[1] == "roam-soon"
    assert len(picks) == 3
    assert "roam-later" not in slugs


def test_free_roam_same_day_prefers_live_music_then_score():
    today = MONDAY
    upcoming = [
        _event(
            slug="roam-market",
            date=WEDNESDAY.isoformat(),
            act="Brewery Maker Market",
            venue="Free Roam Brewing Company",
            category="Festival/Market",
        ),
        _event(
            slug="roam-music",
            date=WEDNESDAY.isoformat(),
            act="Kyle Reed Hemmen",
            venue="Free Roam Brewing Company",
            category="Music",
        ),
        _event(slug="gruene", date=FRIDAY.isoformat(), act="Pat Green", venue="Gruene Hall", ticket="https://example.com/pat"),
        _event(slug="krause", date=SATURDAY.isoformat(), act="Jamie Lin", venue="Krause's Cafe"),
    ]
    picks = catalog.weekend_spotlight(upcoming, [], today=today, limit=3)
    assert picks[0]["slug"] == "roam-music"


def test_free_roam_slot_skipped_when_missing_or_slots_full():
    today = MONDAY
    music = [
        _event(slug="a", date=FRIDAY.isoformat(), act="Pat Green", venue="Gruene Hall", ticket="https://example.com/a"),
        _event(slug="b", date=FRIDAY.isoformat(), act="Cody Canada", venue="John T. Floore's Country Store", ticket="https://example.com/b"),
        _event(slug="c", date=SATURDAY.isoformat(), act="Jamie Lin", venue="Krause's Cafe"),
        _event(slug="d", date=SATURDAY.isoformat(), act="Hank Billings", venue="Sam's Burger Joint"),
    ]
    no_roam = catalog.weekend_spotlight(music, [], today=today, limit=3)
    assert all(not catalog._is_free_roam_venue(event["venue"]) for event in no_roam)
    assert len(no_roam) == 3

    featured = [
        _event(slug="f1", date=FRIDAY.isoformat(), act="Pat Green", venue="Gruene Hall", featured=True),
        _event(slug="f2", date=SATURDAY.isoformat(), act="Cody Canada", venue="John T. Floore's Country Store", featured=True),
        _event(slug="f3", date=SATURDAY.isoformat(), act="Jamie Lin", venue="Krause's Cafe", featured=True),
    ]
    upcoming = featured + [
        _event(slug="roam", date=WEDNESDAY.isoformat(), act="Hank Billings", venue="Free Roam Brewing Company"),
    ]
    full = catalog.weekend_spotlight(upcoming, featured, today=today, limit=3)
    assert [event["slug"] for event in full] == ["f1", "f2", "f3"]

    featured_roam = [
        _event(
            slug="feat-roam",
            date=SATURDAY.isoformat(),
            act="Hank Billings",
            venue="Free Roam Brewing Company",
            featured=True,
        ),
    ]
    upcoming_roam = featured_roam + music + [
        _event(slug="roam-later", date=FRIDAY.isoformat(), act="Kyle Reed", venue="Free Roam Brewing Company"),
    ]
    already = catalog.weekend_spotlight(upcoming_roam, featured_roam, today=today, limit=3)
    roam_picks = [event for event in already if catalog._is_free_roam_venue(event["venue"])]
    assert [event["slug"] for event in roam_picks] == ["feat-roam"]


def test_free_roam_filler_is_skipped_for_next_real_show():
    today = MONDAY
    upcoming = [
        _event(slug="roam-karaoke", date=WEDNESDAY.isoformat(), act="Karaoke Night", venue="Free Roam Brewing Company"),
        _event(slug="roam-show", date=FRIDAY.isoformat(), act="Hank Billings", venue="Free Roam Brewing Company"),
        _event(slug="gruene", date=FRIDAY.isoformat(), act="Pat Green", venue="Gruene Hall", ticket="https://example.com/pat"),
        _event(slug="krause", date=SATURDAY.isoformat(), act="Jamie Lin", venue="Krause's Cafe"),
    ]
    picks = catalog.weekend_spotlight(upcoming, [], today=today, limit=3)
    slugs = [event["slug"] for event in picks]
    assert slugs[0] == "roam-show"
    assert "roam-karaoke" not in slugs


def test_one_show_per_venue_variety():
    today = MONDAY
    upcoming = [
        _event(slug="g1", date=FRIDAY.isoformat(), act="Pat Green", venue="Gruene Hall", ticket="https://example.com/g1"),
        _event(slug="g2", date=SATURDAY.isoformat(), act="Cody Canada", venue="Gruene Hall", ticket="https://example.com/g2"),
        _event(slug="k1", date=SATURDAY.isoformat(), act="Jamie Lin", venue="Krause's Cafe"),
        _event(slug="s1", date=FRIDAY.isoformat(), act="Hank Billings", venue="Sam's Burger Joint"),
    ]
    picks = catalog.weekend_spotlight(upcoming, [], today=today, limit=3)
    venues = [event["venue"] for event in picks]
    slugs = [event["slug"] for event in picks]
    assert len(venues) == len(set(venues))
    assert "g1" in slugs
    assert "g2" not in slugs
    assert set(venues) == {"Gruene Hall", "Krause's Cafe", "Sam's Burger Joint"}


def test_spotlight_score_prefers_named_music_ticketed_and_flagship():
    named_music = _event(act="Pat Green", venue="Neighborhood Hall", category="Music", ticket="")
    generic_music = _event(act="Live Music", venue="Neighborhood Hall", category="Music", ticket="")
    ticketed = _event(act="Pat Green", venue="Neighborhood Hall", category="Music", ticket="https://example.com/tix")
    flagship = _event(act="Pat Green", venue="Gruene Hall", category="Music", ticket="")
    market = _event(act="Farmers Market", venue="The Pearl", category="Festival/Market", ticket="")

    assert catalog._spotlight_score(named_music) > catalog._spotlight_score(generic_music)
    assert catalog._spotlight_score(ticketed) > catalog._spotlight_score(named_music)
    assert catalog._spotlight_score(flagship) > catalog._spotlight_score(named_music)
    assert catalog._spotlight_score(named_music) > catalog._spotlight_score(market)


def test_spotlight_tie_breaks_by_soonest_date_not_act_length():
    today = MONDAY
    upcoming = [
        _event(
            slug="long-later",
            date=SATURDAY.isoformat(),
            act="A Very Long Named Headline Act With Extra Words",
            venue="Gruene Hall",
            ticket="https://example.com/long",
        ),
        _event(
            slug="short-sooner",
            date=FRIDAY.isoformat(),
            act="Pat Green",
            venue="Krause's Cafe",
            ticket="https://example.com/short",
        ),
        _event(
            slug="other",
            date=SATURDAY.isoformat(),
            act="Jamie Lin",
            venue="Sam's Burger Joint",
            ticket="https://example.com/other",
        ),
    ]
    picks = catalog.weekend_spotlight(upcoming, [], today=today, limit=3)
    slugs = [event["slug"] for event in picks]
    assert slugs[0] == "short-sooner"
    assert catalog._spotlight_score(upcoming[0]) == catalog._spotlight_score(upcoming[1])


def test_time_ranges_use_the_start_clock_and_infer_ampm():
    assert catalog.parse_event_time("6:30–10:30pm") == (18, 30)
    assert catalog.parse_event_time("6:30-10:30pm") == (18, 30)
    assert catalog.parse_event_time("6:30 to 10:30pm") == (18, 30)
    assert catalog.parse_event_time("11–2pm") == (11, 0)
    assert catalog.parse_event_time("9–1am") == (21, 0)
    assert catalog.parse_event_time("6:30pm–10:30pm") == (18, 30)
    assert catalog.parse_event_end_time("6:30–10:30pm") == (22, 30)
    assert catalog.parse_event_time("Doors 7pm / 8pm") == (20, 0)
