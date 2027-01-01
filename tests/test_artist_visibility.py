import datetime as dt
import json
from pathlib import Path

import artists
import catalog
import db
import store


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
        "description": fields.get("description") or "Visibility fixture",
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
    artists.reset_match_memo()
    return payload


def _write_overrides(path: Path, *, force_hide=None, force_show=None):
    path.write_text(json.dumps({
        "force_hide": list(force_hide or []),
        "force_show": list(force_show or []),
    }), encoding="utf-8")
    artists.reset_cache()


def test_override_file_ships_walt_force_show_only():
    payload = json.loads(artists.visibility_path().read_text(encoding="utf-8"))
    assert payload.get("force_hide") == []
    assert payload.get("force_show") == ["walt-wilkins"]


def test_alias_slugs_resolve_to_the_same_artist():
    canonical = artists.artist_by_slug("caleb-jolley")
    alias = artists.artist_by_slug("caleb-jolly")
    assert canonical is not None
    assert alias is canonical
    assert alias["slug"] == "caleb-jolley"
    assert alias["name"] == "Caleb Jolley"


def test_active_when_upcoming_local_show_exists(client):
    today = catalog.today_ct()
    _insert_event(
        slug="caleb-upcoming-bevy",
        date=today.isoformat(),
        act="Caleb Jolly",
        venue="The Bevy Hotel",
        area="Boerne",
        group_name="Boerne",
    )
    assert artists.artist_is_visible("caleb-jolley")
    assert artists.artist_is_visible("caleb-jolly")
    page = client.get("/artists/caleb-jolley")
    assert page.status_code == 200
    alias_page = client.get("/artists/caleb-jolly")
    assert alias_page.status_code == 200
    assert "Caleb Jolley" in alias_page.text


def test_active_when_past_show_is_within_90_days(client):
    today = catalog.today_ct()
    recent = (today - dt.timedelta(days=12)).isoformat()
    _insert_event(
        slug="pat-green-recent-past",
        date=recent,
        act="Pat Green",
        venue="Gruene Hall",
        status="ended",
    )
    assert artists.artist_is_visible("pat-green")
    page = client.get("/artists/pat-green")
    assert page.status_code == 200


def test_hidden_when_only_show_is_older_than_90_days(client):
    today = catalog.today_ct()
    stale = (today - dt.timedelta(days=91)).isoformat()
    db.execute("DELETE FROM events WHERE act LIKE ?", ("%Caleb%",))
    _insert_event(
        slug="caleb-stale-bevy",
        date=stale,
        act="Caleb Jolley",
        venue="The Bevy Hotel",
        area="Boerne",
        group_name="Boerne",
        status="ended",
    )
    assert not artists.artist_is_visible("caleb-jolley")
    hidden = client.get("/artists/caleb-jolley", follow_redirects=False)
    assert hidden.status_code == 404
    assert hidden.headers.get("location") in {None, ""}
    assert '<meta name="robots" content="noindex">' in hidden.text
    assert 'href="/artists"' in hidden.text
    alias = client.get("/artists/caleb-jolly", follow_redirects=False)
    assert alias.status_code == 404
    assert '<meta name="robots" content="noindex">' in alias.text


def test_hidden_artist_is_excluded_from_index_sitemap_and_links(client):
    db.execute("DELETE FROM events WHERE act LIKE ? OR act LIKE ?", ("%Caleb%", "%Jolly%"))
    artists.reset_match_memo()
    assert not artists.artist_is_visible("caleb-jolley")

    index = client.get("/artists")
    assert index.status_code == 200
    assert "Caleb Jolley" not in index.text
    assert 'href="/artists/caleb-jolley"' not in index.text
    assert 'href="/artists/caleb-jolly"' not in index.text

    sitemap = client.get("/sitemap.xml").text
    assert "/artists/caleb-jolley</loc>" not in sitemap
    assert "/artists/caleb-jolly</loc>" not in sitemap

    event = _insert_event(
        slug="ended-caleb-plain-text",
        date=(catalog.today_ct() - dt.timedelta(days=120)).isoformat(),
        act="Caleb Jolly",
        venue="The Bevy Hotel",
        area="Boerne",
        group_name="Boerne",
        status="ended",
    )
    page = client.get("/event/" + event["slug"])
    assert page.status_code == 200
    html = page.text
    assert "Caleb Jolley" in html
    assert 'href="/artists/caleb-jolley"' not in html
    assert 'href="/artists/caleb-jolly"' not in html
    assert '<span class="artist-name">Caleb Jolley</span>' in html


def test_hidden_artist_404_is_not_a_redirect_or_soft_200(client):
    db.execute("DELETE FROM events WHERE act LIKE ? OR act LIKE ?", ("%Caleb%", "%Jolly%"))
    artists.reset_match_memo()
    response = client.get("/artists/caleb-jolley", follow_redirects=False)
    assert response.status_code == 404
    assert response.status_code != 301
    assert response.status_code != 302
    assert "artist directory" in response.text
    assert '<meta name="robots" content="noindex">' in response.text


def test_artist_reactivates_when_upcoming_local_show_appears(client):
    db.execute("DELETE FROM events WHERE act LIKE ? OR act LIKE ?", ("%Caleb%", "%Jolly%"))
    artists.reset_match_memo()
    hidden = client.get("/artists/caleb-jolley")
    assert hidden.status_code == 404
    assert "/artists/caleb-jolley</loc>" not in client.get("/sitemap.xml").text

    _insert_event(
        slug="caleb-returns-bevy",
        date=(catalog.today_ct() + dt.timedelta(days=3)).isoformat(),
        act="Caleb Jolley",
        venue="The Bevy Hotel",
        area="Boerne",
        group_name="Boerne",
    )
    assert artists.artist_is_visible("caleb-jolley")
    page = client.get("/artists/caleb-jolley")
    assert page.status_code == 200
    assert "Caleb Jolley" in client.get("/artists").text
    assert "/artists/caleb-jolley</loc>" in client.get("/sitemap.xml").text
    event_page = client.get("/event/caleb-returns-bevy")
    assert 'href="/artists/caleb-jolley"' in event_page.text


def test_refresh_rebuilds_visibility_and_invalidates_cached_artist_page(client, monkeypatch):
    import pagecache
    import app as appmod

    monkeypatch.setenv("HCB_PAGE_CACHE", "1")
    pagecache.invalidate()
    _insert_event(
        slug="cache-caleb-live",
        act="Caleb Jolley",
        venue="The Bevy Hotel",
        area="Boerne",
        group_name="Boerne",
    )
    live = client.get("/artists/caleb-jolley")
    assert live.status_code == 200
    cached = client.get("/artists/caleb-jolley")
    assert cached.status_code == 200
    assert cached.text == live.text

    db.execute("DELETE FROM events WHERE slug = ?", ("cache-caleb-live",))
    stale = client.get("/artists/caleb-jolley")
    assert stale.status_code == 200
    assert stale.text == live.text

    appmod.after_data_change()
    fresh = client.get("/artists/caleb-jolley")
    assert fresh.status_code == 404
    assert '<meta name="robots" content="noindex">' in fresh.text
    assert "/artists/caleb-jolley</loc>" not in client.get("/sitemap.xml").text


def test_force_show_keeps_artist_visible_without_recent_shows(client):
    db.execute(
        "DELETE FROM events WHERE act LIKE ? OR act LIKE ?",
        ("%Walt Wilkins%", "%walt wilkins%"),
    )
    artists.reset_match_memo()
    window = store.events_in_artist_window()
    assert not any(
        artist["slug"] == "walt-wilkins"
        for event in window
        for artist in artists.match_title(event.get("act") or "")
    )

    assert artists.artist_is_visible("walt-wilkins")
    listing = client.get("/artists/walt-wilkins")
    assert listing.status_code == 200
    assert "Walt Wilkins" in listing.text
    alias = client.get("/artists/walt-wilkins-at-hill-top-cafe")
    assert alias.status_code == 200

    index = client.get("/artists")
    assert index.status_code == 200
    assert "Walt Wilkins" in index.text
    assert 'href="/artists/walt-wilkins"' in index.text

    sitemap = client.get("/sitemap.xml").text
    assert "/artists/walt-wilkins</loc>" in sitemap


def test_force_show_and_force_hide_overrides(client, tmp_path, monkeypatch):
    db.execute("DELETE FROM events WHERE act LIKE ? OR act LIKE ?", ("%Caleb%", "%Jolly%"))
    override = tmp_path / "artist_visibility.json"
    monkeypatch.setattr(artists, "VISIBILITY_PATH", override)

    _write_overrides(override)
    assert not artists.artist_is_visible("caleb-jolley")

    _write_overrides(override, force_show=["caleb-jolley"])
    assert artists.artist_is_visible("caleb-jolley")
    assert client.get("/artists/caleb-jolley").status_code == 200

    _insert_event(
        slug="override-caleb-upcoming",
        act="Caleb Jolley",
        venue="The Bevy Hotel",
        area="Boerne",
        group_name="Boerne",
    )
    _write_overrides(override, force_hide=["Caleb Jolly"])
    assert not artists.artist_is_visible("caleb-jolley")
    hidden = client.get("/artists/caleb-jolly")
    assert hidden.status_code == 404
    event_page = client.get("/event/override-caleb-upcoming")
    assert 'href="/artists/caleb-jolley"' not in event_page.text
    artists.reset_cache()
    monkeypatch.undo()
    artists.reset_cache()


def test_non_covered_venue_does_not_keep_artist_active(client):
    db.execute("DELETE FROM events WHERE act LIKE ? OR act LIKE ?", ("%Caleb%", "%Jolly%"))
    _insert_event(
        slug="caleb-out-of-area",
        act="Caleb Jolley",
        venue="Madison Square Garden",
        area="New York",
        group_name="New York",
    )
    assert not artists.covered_venue({
        "venue": "Madison Square Garden",
        "area": "New York",
        "group": "New York",
    })
    assert not artists.artist_is_visible("caleb-jolley")
