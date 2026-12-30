"""Persistence helpers for events, subscribers, submissions, and featured picks."""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import pathlib
import re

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
        "source_url": "https://www.comfortchamber.com/events",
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
        "source_url": "https://www.tapatioclub.com/Signature_Events/Live_Music_Series_(1)",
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
        "source_url": "https://www.banderacowboycapital.com/p/events/weekly-calendar",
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
        "source_url": "https://www.banderacowboycapital.com/p/events/weekly-calendar",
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


def event_by_slug(slug: str):
    row = db.query_one("SELECT * FROM events WHERE slug = ? AND status = 'live'", (slug,))
    return _row_event(row) if row else None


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
        })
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
    return {r["slug"] for r in db.query("SELECT slug FROM events")}


def upsert_scraped(payload: dict):
    events = scraper.apply_groups(list(payload.get("events") or []))
    health = payload.get("venue_health") or {}
    used = _used_slugs()
    existing = {
        (r["date"], r["venue"], r["act"].lower()): r
        for r in db.query("SELECT * FROM events WHERE origin = 'scrape'")
    }
    keep_keys = set()
    featured_slugs = {r["slug"] for r in db.query("SELECT slug FROM events WHERE featured = 1")}
    with db.tx() as conn:
        for raw in events:
            key = (raw["date"], raw["venue"], raw["act"].lower())
            keep_keys.add(key)
            prev = existing.get(key)
            slug = prev["slug"] if prev else catalog.event_slug(raw["date"], raw["venue"], raw["act"], used)
            featured = 1 if slug in featured_slugs or (prev and prev.get("featured")) else 0
            group = catalog.town_for({**raw, "group": raw.get("group")})
            values = (
                slug, raw["date"], raw["venue"], raw.get("area") or "", group,
                raw.get("category") or "", raw["act"], raw.get("time") or "",
                raw.get("ticket") or "", raw.get("source") or "", raw.get("price") or "",
                raw.get("description") or "", "scrape", "live", featured, now_iso(),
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
        # Drop scraped rows that left the window, but keep approved community submissions.
        stale = conn.execute("SELECT id, date, venue, act FROM events WHERE origin = 'scrape'").fetchall()
        for row in stale:
            item = dict(row)
            key = (item["date"], item["venue"], item["act"].lower())
            if key not in keep_keys:
                conn.execute(db._adapt("DELETE FROM events WHERE id = ?"), (item["id"],))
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


def seed_if_empty():
    row = db.query_one("SELECT COUNT(*) AS n FROM events")
    if row and int(row["n"]) > 0:
        return False
    upsert_scraped(load_seed())
    return True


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
