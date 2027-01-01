"""Persistence helpers for events, subscribers, submissions, and featured picks."""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import pathlib
import re

from urllib.parse import quote

import catalog
import db
import scraper

BASE = pathlib.Path(__file__).parent
SEED_PATHS = [BASE / "data" / "events.json", BASE / "events.json"]
EMAIL_RE = re.compile(r"^[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}$", re.I)
MAX_FEATURED = 2

# source_url stays aligned with scraper feed pages. Public pages use website + address.
VENUE_META = {
    "Gruene Hall": {
        "town": "Gruene / New Braunfels",
        "source_url": "https://gruenehall.com/events/",
        "website": "https://gruenehall.com/",
        "address": "1281 Gruene Rd, New Braunfels, TX 78130",
    },
    "Brauntex Theatre": {
        "town": "Gruene / New Braunfels",
        "source_url": "https://brauntex.org/events/",
        "website": "https://brauntex.org/",
        "address": "290 W San Antonio St, New Braunfels, TX 78130",
    },
    "The Pearl": {
        "town": "North SA",
        "source_url": "https://events.atpearl.com/events/",
        "website": "https://atpearl.com/",
        "address": "303 Pearl Pkwy, San Antonio, TX 78215",
    },
    "The Bevy Hotel": {
        "town": "Boerne",
        "source_url": "https://events.timely.fun/e6hnx1k2",
        "website": "https://www.thebevyhotel.com/",
        "address": "101 Herff Rd, Boerne, TX 78006",
    },
    "The Dodging Duck Brewhaus": {
        "town": "Boerne",
        "source_url": "https://events.timely.fun/e6hnx1k2",
        "website": "https://www.dodgingduck.com",
        "address": "402 River Rd, Boerne, TX 78006",
    },
    "Singing Water Vineyards": {
        "town": "Comfort",
        "source_url": "https://theboernelife.com/venue/singing-water-vineyards/",
        "website": "https://singingwater.com/",
        "address": "316 Mill Dam Rd, Comfort, TX 78013",
    },
    "Cocky Rooster Bar": {
        "town": "Comfort",
        "source_url": "https://www.comfortchamber.com/events",
        "website": "https://www.facebook.com/p/The-Cocky-Rooster-Bar-100057410113150/",
        "address": "1014 Front St, Comfort, TX 78013",
    },
    "8th Street Market": {
        "town": "Comfort",
        "kind": "market",
        "source_url": "https://www.comfortchamber.com/events",
        "website": "https://the8thstreetmarket.com/",
        "address": "523 8th St, Comfort, TX 78013",
    },
    "Bending Branch Winery": {
        "town": "Comfort",
        "source_url": "https://bendingbranch.com/events",
        "website": "https://www.bendingbranch.com/",
        "address": "142 Lindner Branch Trail, Comfort, TX 78013",
    },
    "John T. Floore's Country Store": {
        "town": "Helotes",
        "source_url": "https://www.prekindle.com/events/john-t-floores-country-store",
        "website": "https://liveatfloores.com/",
        "address": "14492 Old Bandera Rd, Helotes, TX 78023",
    },
    "Josabi's": {
        "town": "Helotes",
        "source_url": "https://www.josabis.com/",
        "website": "https://www.josabis.com",
        "address": "17200 TX-16 N, Helotes, TX 78023",
    },
    "Sam's Burger Joint": {
        "town": "North SA",
        "source_url": "https://samsburgerjoint.com/calendar/",
        "website": "https://samsburgerjoint.com/",
        "address": "330 E Grayson St, San Antonio, TX 78215",
    },
    "Free Roam Brewing Company": {
        "town": "Boerne",
        "source_url": "https://www.freeroambrewing.com/events",
        "website": "https://www.freeroambrewing.com/",
        "address": "325 S Main St, Boerne, TX 78006",
    },
    "Shopping with Siobhain": {
        "town": "Comfort",
        "kind": "shop",
        "source_url": "https://shoppingwithsiobhain.com/events",
        "website": "https://shoppingwithsiobhain.com/",
        "address": "205 TX-27, Comfort, TX 78013",
    },
    "Whitewater Amphitheater": {
        "town": "Gruene / New Braunfels",
        "source_url": "https://www.whitewaterrocks.com/upcoming-shows",
        "website": "https://www.whitewaterrocks.com/",
        "address": "11860 FM 306, New Braunfels, TX 78132",
    },
    "Tapatio Springs Resort": {
        "town": "Boerne",
        "source_url": "https://www.tapatiosprings.com/event-calendar/",
        "website": "https://www.tapatiosprings.com/",
        "address": "1 Resort Way, Boerne, TX 78006",
    },
    "Krause's Cafe": {
        "town": "Gruene / New Braunfels",
        "source_url": "https://krausescafe.com/events/",
        "website": "https://krausescafe.com/",
        "address": "148 S Castell Ave, New Braunfels, TX 78130",
    },
    "Cave Without a Name": {
        "town": "Boerne",
        "source_url": "https://www.cavewithoutaname.com/event-calendar",
        "website": "https://www.cavewithoutaname.com/",
        "address": "325 Kreutzberg Rd, Boerne, TX 78006",
    },
    "Boerne Market Days": {
        "town": "Boerne",
        "kind": "market",
        "source_url": "https://boernemarketdays.com/",
        "website": "https://boernemarketdays.com/",
        "address": "100 N Main St, Boerne, TX 78006",
    },
    "Cibolo Farmers Market at Herff Farm": {
        "town": "Boerne",
        "kind": "market",
        "source_url": "https://theboernelife.com/series/farmers-market-at-herff-farm/",
        "website": "https://www.cibolo.org/farmers-market",
        "address": "33 Herff Rd, Boerne, TX 78006",
    },
    "Boerne Farmers Market": {
        "town": "Boerne",
        "kind": "market",
        "source_url": "https://theboernelife.com/venue/boerne-farmers-market/",
        "website": "https://www.boernefm.com",
        "address": "157 S Main St, Boerne, TX 78006",
    },
    "Gruene Market Days": {
        "town": "Gruene / New Braunfels",
        "kind": "market",
        "source_url": "https://gruenetexas.com/market-days",
        "website": "https://gruenetexas.com/market-days",
        "address": "1720 Hunter Rd, New Braunfels, TX 78130",
    },
    "New Braunfels Farmers Market": {
        "town": "Gruene / New Braunfels",
        "kind": "market",
        "source_url": "https://nbfarmersmarket.com",
        "website": "https://nbfarmersmarket.com",
        "address": "186 S Castell Ave, New Braunfels, TX 78130",
    },
    "Fredericksburg Trade Days": {
        "town": "Fredericksburg",
        "kind": "market",
        "source_url": "https://fbgtradedays.com",
        "website": "https://fbgtradedays.com",
        "address": "355 Sunday Farms Ln, Fredericksburg, TX 78624",
    },
    "Helotes MarketPlace": {
        "town": "Helotes",
        "kind": "market",
        "source_url": "https://helotesmarketplace.com/schedule",
        "website": "https://helotesmarketplace.com/schedule",
        "address": "14392 Riggs Rd, Helotes, TX 78023",
    },
    "Bandera Market Days": {
        "town": "Bandera",
        "kind": "market",
        "source_url": "https://banderabusiness.com/2026-market-days",
        "website": "https://banderabusiness.com/2026-market-days",
        "address": "500 Main St, Bandera, TX 78003",
    },
    "11th Street Cowboy Bar": {
        "town": "Bandera",
        "source_url": "https://11thstreetcowboybar.com/event-schedule/",
        "website": "https://11thstreetcowboybar.com/event-schedule/",
        "address": "307 11th St, Bandera, TX 78003",
    },
    "Flying L Ranch Resort — Wild West Bar & Grill": {
        "town": "Bandera",
        "source_url": "https://flyingl.com/events-calendar/",
        "website": "https://flyingl.com/",
        "address": "566 Flying L Drive, Bandera, TX 78003",
    },
    "Arkey Blue's Silver Dollar": {
        "town": "Bandera",
        "source_url": "https://www.banderacowboycapital.com/p/events/weekly-calendar",
        "website": "https://www.banderacowboycapital.com/business/arkey-blues-silver-dollar",
        "address": "308 Main St, Bandera, TX 78003",
    },
    "The Longhorn at Way Back Texas": {
        "town": "Bandera",
        "source_url": "https://www.banderacowboycapital.com/location/the-longhorn",
        "website": "https://thelonghornatwaybacktexas.com/",
        "address": "1307 Main St, Bandera, TX 78003",
    },
    "First National Ice Haus": {
        "town": "Bandera",
        "source_url": "https://www.banderacowboycapital.com/p/events/weekly-calendar",
        "website": "https://fnicehaus.com/",
        "address": "317 Main St, Bandera, TX 78003",
    },
    "Wildhorse Saloon": {
        "town": "Bandera",
        "source_url": "https://www.banderacowboycapital.com/location/wild-horse-saloon",
        "website": "https://www.banderacowboycapital.com/location/wild-horse-saloon",
        "address": "134 River Bend Rd, Bandera, TX 78003",
    },
    "Luckenbach Texas": {
        "town": "Luckenbach",
        "source_url": "https://www.luckenbachtexas.com/calendar",
        "website": "https://www.luckenbachtexas.com/",
        "address": "412 Luckenbach Town Loop, Fredericksburg, TX 78624",
    },
    "Hondo's on Main": {
        "town": "Fredericksburg",
        "source_url": "https://www.hondosonmain.com/livemusic",
        "website": "https://www.hondosonmain.com/",
        "address": "312 W Main St, Fredericksburg, TX 78624",
    },
    "Crossroads Saloon": {
        "town": "Fredericksburg",
        "source_url": "https://crossroads-texas.com/calendar",
        "website": "https://crossroads-texas.com/",
        "address": "305 W Main St, Fredericksburg, TX 78624",
    },
    "Rockbox Theater": {
        "town": "Fredericksburg",
        "source_url": "https://www.rockboxtheater.com/",
        "website": "https://www.rockboxtheater.com/",
        "address": "109 N Llano St, Fredericksburg, TX 78624",
    },
    "Altstadt Brewery": {
        "town": "Fredericksburg",
        "source_url": "https://altstadtbeer.com/happenings",
        "website": "https://altstadtbeer.com/",
        "address": "6120 E US Hwy 290, Fredericksburg, TX 78624",
    },
    "Hill Top Cafe": {
        "town": "Fredericksburg",
        "source_url": "https://www.hilltopcafe.com/events",
        "website": "https://www.hilltopcafe.com/",
        "address": "10661 US-87, Fredericksburg, TX 78624",
    },
    "Albert Dance Hall": {
        "town": "Fredericksburg",
        "area_label": "Albert · near Fredericksburg",
        "source_url": "https://alberttexas.com/pages/live-music",
        "website": "https://alberttexas.com/",
        "address": "5435 S RR 1623, Albert-Stonewall, TX 78671",
    },
    "The Club at Barons CreekSide": {
        "town": "Fredericksburg",
        "source_url": "https://www.baronscreekside.com/the-club.html",
        "website": "https://www.baronscreekside.com/",
        "address": "316 Goehmann Ln, Fredericksburg, TX 78624",
    },
    "Salvador DOBBS": {
        "town": "Boerne",
        "source_url": "https://theboernelife.com/venue/salvador-dobbs/",
        "website": "https://salvadordobbs.com/",
        "address": "512 River Rd, Boerne, TX 78006",
    },
}


def venue_record(venue: str) -> dict:
    """Lookup verified public venue details. Works on existing DBs with no wipe."""
    meta = VENUE_META.get(venue) or {}
    town = meta.get("town") or ""
    source_url = meta.get("source_url") or ""
    website = catalog.safe_http_url(meta.get("website") or "")
    address = (meta.get("address") or "").strip()
    place = {
        "venue": venue,
        "town": town,
        "kind": (meta.get("kind") or "").strip(),
        "area_label": (meta.get("area_label") or "").strip(),
        "source_url": source_url,
        "website": website,
        "address": address,
        "photos": meta.get("photos") or {},
        "google_maps": "",
        "apple_maps": "",
        "waze": "",
    }
    if address:
        place["google_maps"] = catalog.google_maps_url(venue, address)
        place["apple_maps"] = catalog.apple_maps_url(venue, address)
        place["waze"] = catalog.waze_url(address)
    return place


def now_iso():
    return scraper.now_ct().isoformat(timespec="seconds")


def last_refresh():
    """ISO timestamp of the last successful scraper write, or None."""
    return db.get_meta("last_refresh")


def valid_email(email: str) -> bool:
    return bool(EMAIL_RE.match((email or "").strip()))


def load_seed():
    for path in SEED_PATHS:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    return {"events": [], "venue_health": {}, "generated": None}


def _row_event(row):
    event = dict(row)
    event["group"] = event.get("group_name") or catalog.town_for(event)
    event["featured"] = bool(event.get("featured"))
    return event


def live_events():
    rows = db.query(
        "SELECT * FROM events WHERE status = 'live' ORDER BY date, time, venue, act"
    )
    return [_row_event(r) for r in rows]


def upcoming_events(today=None):
    today = today or catalog.today_ct()
    return [e for e in live_events() if e["date"] >= today.isoformat()]


ARTIST_RECENT_DAYS = 90


def events_in_artist_window(today=None, days=None):
    """Live and ended events from the last `days` Chicago dates through upcoming."""
    today = today or catalog.today_ct()
    window = ARTIST_RECENT_DAYS if days is None else int(days)
    start = (today - dt.timedelta(days=window)).isoformat()
    rows = db.query(
        """SELECT * FROM events
           WHERE status IN ('live', 'ended') AND date >= ?
           ORDER BY date, time, venue, act""",
        (start,),
    )
    return [_row_event(r) for r in rows]


def event_by_slug(slug: str):
    row = db.query_one(
        "SELECT * FROM events WHERE slug = ? AND status IN ('live', 'ended')",
        (slug,),
    )
    return _row_event(row) if row else None


def event_by_id(event_id):
    if not event_id:
        return None
    row = db.query_one("SELECT * FROM events WHERE id = ?", (event_id,))
    return _row_event(row) if row else None


def town_redirect_path(event_or_row) -> str:
    town_slug = ""
    try:
        import seo
        town_slug = seo.landing_slug_for(event_or_row or {})
    except Exception:
        town_slug = catalog.town_page_slug(catalog.town_for(event_or_row or {}))
    return "/" + (town_slug or "venues")


def record_slug(slug, *, event_id=None, canonical_slug="", redirect_to="", venue="", town="", date="", act=""):
    slug = (slug or "").strip()
    if not slug:
        return
    db.execute(
        """INSERT INTO slug_history(slug, event_id, canonical_slug, redirect_to, venue, town, date, act, created_at)
           VALUES (?,?,?,?,?,?,?,?,?)
           ON CONFLICT(slug) DO UPDATE SET
             event_id=excluded.event_id,
             canonical_slug=excluded.canonical_slug,
             redirect_to=excluded.redirect_to,
             venue=excluded.venue,
             town=excluded.town,
             date=excluded.date,
             act=excluded.act""",
        (
            slug, event_id, canonical_slug or slug, redirect_to or "",
            venue or "", town or "", date or "", act or "", now_iso(),
        ),
    )


def register_event_slug(event: dict):
    if not event or not event.get("slug"):
        return
    record_slug(
        event["slug"],
        event_id=event.get("id"),
        canonical_slug=event["slug"],
        venue=event.get("venue") or "",
        town=catalog.town_for(event),
        date=event.get("date") or "",
        act=event.get("act") or "",
    )


def resolve_event_request(slug: str):
    """Return ('page', event), ('redirect', path), or ('missing', None)."""
    slug = (slug or "").strip()
    if not slug:
        return "missing", None
    event = event_by_slug(slug)
    if event:
        register_event_slug(event)
        return "page", event
    history = db.query_one("SELECT * FROM slug_history WHERE slug = ?", (slug,))
    if not history:
        return "missing", None
    target = (history.get("canonical_slug") or "").strip()
    if target and target != slug:
        current = event_by_slug(target)
        if current:
            return "redirect", "/event/" + current["slug"]
        nested = db.query_one("SELECT * FROM slug_history WHERE slug = ?", (target,))
        if nested and nested.get("redirect_to"):
            return "redirect", nested["redirect_to"]
        if nested and nested.get("canonical_slug") and nested["canonical_slug"] != target:
            current = event_by_slug(nested["canonical_slug"])
            if current:
                return "redirect", "/event/" + current["slug"]
    redirect_to = (history.get("redirect_to") or "").strip()
    if redirect_to:
        return "redirect", finalize_stored_redirect(history, redirect_to)
    if history.get("event_id"):
        current = event_by_id(history["event_id"])
        if current and current.get("status") in {"live", "ended"}:
            if current["slug"] != slug:
                return "redirect", "/event/" + current["slug"]
            return "page", current
        if current and current.get("status") == "removed":
            return "redirect", venue_or_town_redirect_path(current)
    return "redirect", venue_or_town_redirect_path(history)


def finalize_stored_redirect(history, redirect_to: str) -> str:
    """Collapse town fallbacks onto a published venue page so the hop is final."""
    target = (redirect_to or "").strip()
    if not target or target.startswith("/event/") or target.startswith("/venues/"):
        return target
    venue = ""
    if isinstance(history, dict):
        venue = (history.get("venue") or "").strip()
    href = venue_or_town_redirect_path({"venue": venue, "town": (history or {}).get("town") if isinstance(history, dict) else ""})
    if href.startswith("/venues/"):
        return href
    if target.rstrip("/") == "/luckenbach":
        try:
            import venues
            return venues.page_path("Luckenbach Texas") or target
        except Exception:
            return target
    return target


def rewrite_stored_venue_redirects() -> int:
    """Point stored event fallbacks at the final venue URL in one hop."""
    updated = 0
    rows = db.query("SELECT * FROM slug_history WHERE redirect_to != ''")
    for row in rows:
        slug = (row.get("slug") or "").strip()
        if slug.startswith("venue:"):
            continue
        current = (row.get("redirect_to") or "").strip()
        final = finalize_stored_redirect(row, current)
        if final and final != current:
            db.execute(
                "UPDATE slug_history SET redirect_to = ? WHERE slug = ?",
                (final, slug),
            )
            updated += 1
    return updated


def venue_or_town_redirect_path(event_or_row) -> str:
    """Send removed events to a published venue page when the history names one."""
    venue = ""
    if isinstance(event_or_row, dict):
        venue = (event_or_row.get("venue") or "").strip()
    try:
        import venues
        href = venues.venue_page_href(venue)
        if href:
            return href
    except Exception:
        pass
    return town_redirect_path(event_or_row)


def mark_past_events_ended(today=None):
    today = today or catalog.today_ct()
    db.execute(
        "UPDATE events SET status = 'ended' WHERE status = 'live' AND date < ?",
        (today.isoformat(),),
    )


def featured_events(today=None):
    today = today or catalog.today_ct()
    rows = db.query(
        "SELECT * FROM events WHERE status = 'live' AND featured = 1 AND date >= ? ORDER BY date, time",
        (today.isoformat(),),
    )
    return [_row_event(r) for r in rows][:MAX_FEATURED]


def venue_health_rows():
    health = {r["venue"]: r for r in db.query("SELECT * FROM venue_health")}
    upcoming = upcoming_events()
    counts = {}
    for e in upcoming:
        counts[e["venue"]] = counts.get(e["venue"], 0) + 1
    rows = []
    for venue in scraper.TRACKED_VENUES:
        place = venue_record(venue)
        h = health.get(venue) or {}
        rows.append({
            "venue": venue,
            "town": h.get("town") or place["town"],
            "source_url": h.get("source_url") or place["source_url"],
            "status": h.get("status") or "unknown",
            "count": counts.get(venue, 0),
            "last_ok": h.get("last_ok"),
            "error": h.get("error"),
        })
    return rows


def _next_show_payload(event: dict | None) -> dict | None:
    if not event:
        return None
    slug = event.get("slug") or ""
    ticket = catalog.safe_http_url(event.get("ticket") or "")
    source = catalog.safe_http_url(event.get("source") or "")
    href = f"/event/{slug}" if slug else (ticket or source)
    return {
        "title": catalog.display_title(event),
        "date": event.get("date") or "",
        "pretty_date": catalog.format_pretty_date(event.get("date") or ""),
        "slug": slug,
        "href": href,
        "ticket": ticket,
        "source": source,
    }


def public_venue_rows():
    """Reader-facing venue directory fields only — no scraper status or errors."""
    upcoming = upcoming_events()
    next_by_venue = {}
    for event in upcoming:
        venue = event.get("venue") or ""
        if venue and venue not in next_by_venue:
            next_by_venue[venue] = event
    rows = []
    for row in venue_health_rows():
        place = venue_record(row["venue"])
        town = catalog.venue_directory_town(row["town"] or place["town"], place["town"])
        kind = place.get("kind") or ""
        rows.append({
            "venue": row["venue"],
            "town": town or row["town"] or place["town"],
            "area_label": place.get("area_label") or "",
            "kind": kind,
            "is_market": catalog.is_market_or_shop_venue(row["venue"], kind=kind),
            "count": row["count"],
            "address": place["address"],
            "website": place["website"],
            "google_maps": place["google_maps"],
            "apple_maps": place["apple_maps"],
            "waze": place["waze"],
            "next_show": _next_show_payload(next_by_venue.get(row["venue"])),
            "page_href": "",
        })
    try:
        import venues
        for row in rows:
            row["page_href"] = venues.venue_page_href(row["venue"])
            row["directory_href"] = venues.directory_href(row["venue"])
    except Exception:
        for row in rows:
            row["directory_href"] = "/?q=" + quote(row["venue"])
    return rows


def public_venue_directory(today=None):
    """Venues grouped by nav town, A–Z, with markets after music rooms."""
    today = today or catalog.today_ct()
    rows = public_venue_rows()
    upcoming = upcoming_events(today)
    counts = {}
    next_by_venue = {}
    for event in upcoming:
        venue = event.get("venue") or ""
        if not venue:
            continue
        counts[venue] = counts.get(venue, 0) + 1
        if venue not in next_by_venue:
            next_by_venue[venue] = event
    for row in rows:
        row["count"] = counts.get(row["venue"], 0)
        row["next_show"] = _next_show_payload(next_by_venue.get(row["venue"]))

    sections = []
    for town, _label in catalog.TOWNS:
        town_rows = [row for row in rows if row["town"] == town]
        music = sorted(
            [row for row in town_rows if not row["is_market"]],
            key=lambda row: catalog.venue_sort_name(row["venue"]),
        )
        markets = sorted(
            [row for row in town_rows if row["is_market"]],
            key=lambda row: catalog.venue_sort_name(row["venue"]),
        )
        ordered = music + markets
        sections.append({
            "town": town,
            "anchor": catalog.town_slug(town),
            "page_slug": catalog.town_page_slug(town),
            "venue_count": len(ordered),
            "show_count": sum(row["count"] for row in ordered),
            "music": music,
            "markets": markets,
            "venues": ordered,
        })
    leftover = [row for row in rows if row["town"] not in {t[0] for t in catalog.TOWNS}]
    if leftover:
        leftover.sort(key=lambda row: catalog.venue_sort_name(row["venue"]))
        sections.append({
            "town": leftover[0]["town"] or "Hill Country",
            "anchor": catalog.town_slug(leftover[0]["town"] or "hill-country"),
            "page_slug": catalog.town_page_slug(leftover[0]["town"] or ""),
            "venue_count": len(leftover),
            "show_count": sum(row["count"] for row in leftover),
            "music": leftover,
            "markets": [],
            "venues": leftover,
        })
    return sections


def _used_slugs():
    used = {r["slug"] for r in db.query("SELECT slug FROM events")}
    used.update(r["slug"] for r in db.query("SELECT slug FROM slug_history"))
    return used


def _identity_key(event: dict):
    return (
        event.get("date") or "",
        event.get("venue") or "",
        catalog.normalize_artist_name(event.get("act") or ""),
        catalog.event_start_key(event),
    )


def _match_existing(raw, existing_rows, claimed_ids):
    ticket = (raw.get("ticket") or "").strip()
    date = raw.get("date") or ""
    venue = raw.get("venue") or ""
    act_key = (raw.get("act") or "").lower()
    norm = catalog.normalize_artist_name(raw.get("act") or "")
    start = catalog.event_start_key(raw)
    candidates = []
    for row in existing_rows:
        if row["id"] in claimed_ids:
            continue
        if (row.get("date") or "") != date or (row.get("venue") or "") != venue:
            continue
        candidates.append(row)
    for row in candidates:
        if ticket and (row.get("ticket") or "").strip() == ticket:
            return row
    for row in candidates:
        if (row.get("act") or "").lower() == act_key:
            return row
    for row in candidates:
        if (
            catalog.normalize_artist_name(row.get("act") or "") == norm
            and catalog.event_start_key(row) == start
        ):
            return row
    return None


def upsert_scraped(payload: dict):
    events = scraper.apply_groups(list(payload.get("events") or []))
    health = payload.get("venue_health") or {}
    used = _used_slugs()
    existing_rows = [
        dict(r) for r in db.query("SELECT * FROM events WHERE origin = 'scrape'")
    ]
    claimed_ids = set()
    kept_slugs = set()
    featured_slugs = {r["slug"] for r in db.query("SELECT slug FROM events WHERE featured = 1")}
    today = catalog.today_ct().isoformat()
    with db.tx() as conn:
        for raw in events:
            prev = _match_existing(raw, existing_rows, claimed_ids)
            if prev:
                claimed_ids.add(prev["id"])
            slug = prev["slug"] if prev else catalog.event_slug(raw["date"], raw["venue"], raw["act"], used)
            kept_slugs.add(slug)
            featured = 1 if slug in featured_slugs or (prev and prev.get("featured")) else 0
            group = catalog.town_for({**raw, "group": raw.get("group")})
            status = "ended" if (raw.get("date") or "") < today else "live"
            values = (
                slug, raw["date"], raw["venue"], raw.get("area") or "", group,
                raw.get("category") or "", raw["act"], raw.get("time") or "",
                raw.get("ticket") or "", raw.get("source") or "", raw.get("price") or "",
                raw.get("description") or "", "scrape", status, featured, now_iso(),
            )
            if prev:
                conn.execute(
                    db._adapt(
                        """UPDATE events SET slug=?, date=?, venue=?, area=?, group_name=?, category=?,
                           act=?, time=?, ticket=?, source=?, price=?, description=?, origin=?, status=?,
                           featured=? WHERE id=?"""
                    ),
                    values[:-1] + (prev["id"],),
                )
            else:
                conn.execute(
                    db._adapt(
                        """INSERT INTO events(slug, date, venue, area, group_name, category, act, time,
                           ticket, source, price, description, origin, status, featured, created_at)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"""
                    ),
                    values,
                )
        stale = conn.execute(
            "SELECT id, slug, date, venue, act, area, group_name, status FROM events WHERE origin = 'scrape'"
        ).fetchall()
        live_now = [
            dict(r) for r in conn.execute(
                "SELECT id, slug, date, venue, act, time, status FROM events WHERE origin = 'scrape'"
            ).fetchall()
        ]
        for row in stale:
            item = dict(row)
            if item["id"] in claimed_ids or item.get("slug") in kept_slugs:
                continue
            if (item.get("date") or "") < today:
                conn.execute(
                    db._adapt("UPDATE events SET status = 'ended' WHERE id = ?"),
                    (item["id"],),
                )
                continue
            replacement = None
            for current in live_now:
                if current["id"] == item["id"] or current["id"] not in claimed_ids:
                    continue
                if catalog.events_are_duplicates(item, current) or (
                    current.get("date") == item.get("date")
                    and current.get("venue") == item.get("venue")
                    and catalog.normalize_artist_name(current.get("act") or "")
                    == catalog.normalize_artist_name(item.get("act") or "")
                ):
                    replacement = current
                    break
            conn.execute(
                db._adapt("UPDATE events SET status = 'removed' WHERE id = ?"),
                (item["id"],),
            )
            if replacement:
                conn.execute(
                    db._adapt(
                        """INSERT INTO slug_history(slug, event_id, canonical_slug, redirect_to, venue, town, date, act, created_at)
                           VALUES (?,?,?,?,?,?,?,?,?)
                           ON CONFLICT(slug) DO UPDATE SET
                             event_id=excluded.event_id,
                             canonical_slug=excluded.canonical_slug,
                             redirect_to=excluded.redirect_to"""
                    ),
                    (
                        item["slug"], replacement["id"], replacement["slug"],
                        "/event/" + replacement["slug"], item.get("venue") or "",
                        item.get("group_name") or "", item.get("date") or "",
                        item.get("act") or "", now_iso(),
                    ),
                )
        for venue, meta in health.items():
            place = venue_record(venue)
            town, source = place["town"], place["source_url"]
            conn.execute(
                db._adapt(
                    """INSERT INTO venue_health(venue, town, source_url, status, count, last_ok, error)
                       VALUES (?,?,?,?,?,?,?)
                       ON CONFLICT(venue) DO UPDATE SET town=excluded.town, source_url=excluded.source_url,
                       status=excluded.status, count=excluded.count, last_ok=excluded.last_ok, error=excluded.error"""
                ),
                (
                    venue, town, source, meta.get("status"), meta.get("count") or 0,
                    meta.get("last_ok"), meta.get("error"),
                ),
            )
        conn.execute(
            db._adapt(
                "INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value"
            ),
            ("last_refresh", payload.get("generated") or now_iso()),
        )
    for slug in kept_slugs:
        row = db.query_one("SELECT * FROM events WHERE slug = ?", (slug,))
        if row:
            register_event_slug(_row_event(row))
    mark_past_events_ended()


def seed_if_empty():
    row = db.query_one("SELECT COUNT(*) AS n FROM events")
    seeded = False
    if not row or int(row["n"]) == 0:
        upsert_scraped(load_seed())
        seeded = True
    if db.get_meta("slug_backfill_done") != "1":
        backfill_issued_slugs()
        db.set_meta("slug_backfill_done", "1")
    mark_past_events_ended()
    try:
        import venues
        venues.record_public_redirects()
        venues.sync_page_state(launch=True)
    except Exception:
        pass
    return seeded


BACKFILL_PATH = BASE / "data" / "slug_backfill.json"


def load_slug_backfill(path=None):
    path = pathlib.Path(path) if path else BACKFILL_PATH
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    if isinstance(payload, dict):
        return payload.get("slugs") or []
    return payload if isinstance(payload, list) else []


def _acts_match(left: str, right: str) -> bool:
    if (left or "").lower() == (right or "").lower():
        return True
    left_norm = catalog.normalize_artist_name(left)
    right_norm = catalog.normalize_artist_name(right)
    if left_norm and left_norm == right_norm:
        return True
    if left_norm and right_norm and left_norm.replace(" ", "") == right_norm.replace(" ", ""):
        return True
    return catalog.slugify(left or "") == catalog.slugify(right or "")


def _find_live_or_ended_match(item, events=None):
    date = item.get("date") or ""
    venue = item.get("venue") or ""
    act = item.get("act") or ""
    ticket = (item.get("ticket") or "").strip()
    pool = events if events is not None else [
        _row_event(r) for r in db.query(
            "SELECT * FROM events WHERE status IN ('live', 'ended')"
        )
    ]
    same_day = [
        event for event in pool
        if (event.get("date") or "") == date and (event.get("venue") or "") == venue
    ]
    exact = [event for event in same_day if _acts_match(event.get("act") or "", act)]
    if len(exact) == 1:
        return exact[0]
    slug_hits = [
        event for event in exact
        if catalog.slugify(event.get("act") or "") == catalog.slugify(act)
        or (event.get("act") or "").lower() == act.lower()
    ]
    if slug_hits:
        return slug_hits[0]
    if exact:
        return exact[0]
    if ticket:
        ticket_rows = [
            event for event in pool
            if (event.get("venue") or "") == venue and (event.get("ticket") or "").strip() == ticket
        ]
        named = [event for event in ticket_rows if _acts_match(event.get("act") or "", act)]
        if len(named) == 1:
            return named[0]
        if len(ticket_rows) == 1 and _acts_match(ticket_rows[0].get("act") or "", act):
            return ticket_rows[0]
    venue_rows = [
        event for event in pool
        if (event.get("venue") or "") == venue and _acts_match(event.get("act") or "", act)
    ]
    if len(venue_rows) == 1:
        return venue_rows[0]
    return None


def backfill_issued_slugs(path=None):
    """Register previously issued slugs so historical URLs never 404."""
    today = catalog.today_ct().isoformat()
    events = [_row_event(r) for r in db.query("SELECT * FROM events")]
    by_slug = {event["slug"]: event for event in events if event.get("slug")}
    history = {row["slug"] for row in db.query("SELECT slug FROM slug_history")}
    inserted = 0
    redirected = 0
    stamp = now_iso()
    # Warm the venue slug cache before the write transaction. A DB read from
    # inside db.tx() would wait forever on the connection lock.
    try:
        import venues
        venues.load_published_slugs()
    except Exception:
        pass
    with db.tx() as conn:
        for item in load_slug_backfill(path):
            slug = (item.get("slug") or "").strip()
            if not slug:
                continue
            existing_event = by_slug.get(slug)
            if existing_event:
                conn.execute(
                    db._adapt(
                        """INSERT INTO slug_history(slug, event_id, canonical_slug, redirect_to, venue, town, date, act, created_at)
                           VALUES (?,?,?,?,?,?,?,?,?)
                           ON CONFLICT(slug) DO UPDATE SET
                             event_id=excluded.event_id,
                             canonical_slug=excluded.canonical_slug,
                             redirect_to=excluded.redirect_to,
                             venue=excluded.venue,
                             town=excluded.town,
                             date=excluded.date,
                             act=excluded.act"""
                    ),
                    (
                        slug, existing_event.get("id"), slug, "",
                        existing_event.get("venue") or "", catalog.town_for(existing_event),
                        existing_event.get("date") or "", existing_event.get("act") or "", stamp,
                    ),
                )
                history.add(slug)
                continue
            if slug in history:
                continue
            match = _find_live_or_ended_match(item, events)
            if match and match.get("slug") != slug:
                conn.execute(
                    db._adapt(
                        """INSERT INTO slug_history(slug, event_id, canonical_slug, redirect_to, venue, town, date, act, created_at)
                           VALUES (?,?,?,?,?,?,?,?,?)
                           ON CONFLICT(slug) DO UPDATE SET
                             event_id=excluded.event_id,
                             canonical_slug=excluded.canonical_slug,
                             redirect_to=excluded.redirect_to"""
                    ),
                    (
                        slug, match.get("id"), match["slug"], "/event/" + match["slug"],
                        item.get("venue") or match.get("venue") or "", catalog.town_for(item),
                        item.get("date") or "", item.get("act") or "", stamp,
                    ),
                )
                history.add(slug)
                redirected += 1
                continue
            date = item.get("date") or ""
            keep_page = not item.get("redirect_only") and date and (
                item.get("act") or item.get("venue")
            )
            if keep_page and date < today:
                group = catalog.town_for(item)
                conn.execute(
                    db._adapt(
                        """INSERT INTO events(slug, date, venue, area, group_name, category, act, time, ticket, source,
                           price, description, origin, status, featured, created_at)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?,?, 'scrape', 'ended', 0, ?)"""
                    ),
                    (
                        slug, date, item.get("venue") or "", item.get("area") or "", group,
                        item.get("category") or "Music", item.get("act") or "Event",
                        item.get("time") or "", item.get("ticket") or "", item.get("source") or "",
                        item.get("price") or "", item.get("description") or "", stamp,
                    ),
                )
                inserted += 1
                history.add(slug)
                continue
            conn.execute(
                db._adapt(
                    """INSERT INTO slug_history(slug, event_id, canonical_slug, redirect_to, venue, town, date, act, created_at)
                       VALUES (?,?,?,?,?,?,?,?,?)
                       ON CONFLICT(slug) DO UPDATE SET
                         redirect_to=excluded.redirect_to,
                         venue=excluded.venue,
                         town=excluded.town,
                         date=excluded.date,
                         act=excluded.act"""
                ),
                (
                    slug, None, slug, town_redirect_path(item),
                    item.get("venue") or "", catalog.town_for(item),
                    date, item.get("act") or "", stamp,
                ),
            )
            history.add(slug)
            redirected += 1
        for event in [_row_event(r) for r in conn.execute("SELECT * FROM events").fetchall()]:
            conn.execute(
                db._adapt(
                    """INSERT INTO slug_history(slug, event_id, canonical_slug, redirect_to, venue, town, date, act, created_at)
                       VALUES (?,?,?,?,?,?,?,?,?)
                       ON CONFLICT(slug) DO UPDATE SET
                         event_id=excluded.event_id,
                         canonical_slug=excluded.canonical_slug"""
                ),
                (
                    event["slug"], event.get("id"), event["slug"], "",
                    event.get("venue") or "", catalog.town_for(event),
                    event.get("date") or "", event.get("act") or "", stamp,
                ),
            )
    return {"inserted": inserted, "redirected": redirected}


def previous_from_db():
    prev_events, prev_health = {}, {}
    for e in live_events():
        if e.get("origin") != "scrape":
            continue
        prev_events.setdefault(e["venue"], []).append({
            "date": e["date"], "venue": e["venue"], "area": e["area"], "category": e["category"],
            "act": e["act"], "time": e["time"], "ticket": e["ticket"], "source": e["source"],
            "price": e["price"], "description": e.get("description") or "",
            "group": e.get("group_name") or e.get("group"),
        })
    for h in db.query("SELECT * FROM venue_health"):
        prev_health[h["venue"]] = {
            "status": h["status"], "count": h["count"], "last_ok": h["last_ok"], "error": h["error"],
        }
    if not prev_events:
        seed = load_seed()
        for e in seed.get("events") or []:
            prev_events.setdefault(e.get("venue", ""), []).append(e)
        prev_health = seed.get("venue_health") or prev_health
    return prev_events, prev_health


def refresh_scrapers():
    prev_events, prev_health = previous_from_db()
    payload = scraper.collect(prev_events=prev_events, prev_health=prev_health)
    upsert_scraped(payload)
    # Keep a JSON snapshot for the scraper's own fallback path.
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    (BASE / "events.json").write_text(text, encoding="utf-8")
    (BASE / "data").mkdir(exist_ok=True)
    (BASE / "data" / "events.json").write_text(text, encoding="utf-8")
    return payload


def add_subscriber(email: str):
    email = (email or "").strip().lower()
    if not valid_email(email):
        return False, "Please enter a valid email address."
    existing = db.query_one("SELECT id FROM subscribers WHERE email = ?", (email,))
    if existing:
        return True, "You're already on the Thursday Hill Country Picks list."
    db.execute(
        "INSERT INTO subscribers(email, created_at) VALUES(?, ?)",
        (email, now_iso()),
    )
    return True, "You're on the list. Watch for Thursday Hill Country Picks."


def subscribers():
    return db.query("SELECT email, created_at FROM subscribers ORDER BY created_at")


def subscribers_csv() -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["email", "created_at"])
    for row in subscribers():
        writer.writerow([row["email"], row["created_at"]])
    return buf.getvalue()


def add_submission(data: dict):
    db.execute(
        """INSERT INTO submissions(title, date, start_time, venue, town, category, price, ticket_url,
           description, submitter_email, status, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?, 'pending', ?)""",
        (
            data["title"], data["date"], data.get("start_time") or "", data["venue"], data["town"],
            data.get("category") or "", data.get("price") or "", data.get("ticket_url") or "",
            data.get("description") or "", data["submitter_email"], now_iso(),
        ),
    )


def pending_submissions():
    return db.query("SELECT * FROM submissions WHERE status = 'pending' ORDER BY created_at")


def approve_submission(sub_id: int):
    sub = db.query_one("SELECT * FROM submissions WHERE id = ?", (sub_id,))
    if not sub:
        return None
    used = _used_slugs()
    slug = catalog.event_slug(sub["date"], sub["venue"], sub["title"], used)
    area = sub["town"]
    group = catalog.TOWN_SLUGS.get(catalog.slugify(sub["town"]), sub["town"])
    if sub["town"] in {t[0] for t in catalog.TOWNS}:
        group = sub["town"]
    db.execute(
        """INSERT INTO events(slug, date, venue, area, group_name, category, act, time, ticket, source,
           price, description, origin, status, featured, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?, 'submission', 'live', 0, ?)""",
        (
            slug, sub["date"], sub["venue"], area, group, sub.get("category") or "Music",
            sub["title"], sub.get("start_time") or "", sub.get("ticket_url") or "",
            sub.get("ticket_url") or "", sub.get("price") or "", sub.get("description") or "",
            now_iso(),
        ),
    )
    event = db.query_one("SELECT * FROM events WHERE slug = ?", (slug,))
    db.execute(
        "UPDATE submissions SET status = 'approved', event_id = ? WHERE id = ?",
        (event["id"], sub_id),
    )
    register_event_slug(_row_event(event))
    return _row_event(event)


def reject_submission(sub_id: int):
    db.execute("UPDATE submissions SET status = 'rejected' WHERE id = ?", (sub_id,))


def set_featured(event_id: int, featured: bool):
    event = db.query_one("SELECT * FROM events WHERE id = ?", (event_id,))
    if not event:
        return False, "Event not found."
    if featured:
        current = db.query(
            "SELECT id FROM events WHERE featured = 1 AND status = 'live' AND date >= ?",
            (catalog.today_ct().isoformat(),),
        )
        ids = {r["id"] for r in current}
        if event_id not in ids and len(ids) >= MAX_FEATURED:
            return False, "Only two Featured Picks can be active at once."
        db.execute("UPDATE events SET featured = 1 WHERE id = ?", (event_id,))
        return True, "Marked as a Featured Pick."
    db.execute("UPDATE events SET featured = 0 WHERE id = ?", (event_id,))
    return True, "Removed from Featured Picks."


def add_inquiry(name, email, business, message):
    db.execute(
        "INSERT INTO inquiries(name, email, business, message, created_at) VALUES (?,?,?,?,?)",
        (name, email, business, message, now_iso()),
    )


def inquiries():
    return db.query("SELECT * FROM inquiries ORDER BY created_at DESC")
