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

VENUE_META = {
    "Gruene Hall": ("Gruene / New Braunfels", "https://gruenehall.com/events/"),
    "Brauntex Theatre": ("Gruene / New Braunfels", "https://brauntex.org/events/"),
    "The Pearl": ("North SA", "https://events.atpearl.com/events/"),
    "The Bevy Hotel": ("Boerne", "https://theboernelife.com/venue/the-bevy-hotel-boerne/"),
    "Singing Water Vineyards": ("Comfort", "https://theboernelife.com/venue/singing-water-vineyards/"),
    "Cocky Rooster Bar": ("Comfort", "https://www.comfortchamber.com/events"),
    "8th Street Market": ("Comfort", "https://www.comfortchamber.com/events"),
    "Bending Branch Winery": ("Comfort", "https://www.comfortchamber.com/events"),
    "John T. Floore's Country Store": ("Helotes", "https://www.prekindle.com/events/john-t-floores-country-store"),
    "Sam's Burger Joint": ("North SA", "https://samsburgerjoint.com/calendar/"),
    "Free Roam Brewing Company": ("Boerne", "https://www.freeroambrewing.com/events"),
    "Shopping with Siobhain": ("Comfort", "https://shoppingwithsiobhain.com/events"),
    "Whitewater Amphitheater": ("Gruene / New Braunfels", "https://www.whitewaterrocks.com/upcoming-shows"),
    "Tapatio Springs Resort": ("Boerne", "https://www.tapatioclub.com/Signature_Events/Live_Music_Series_(1)"),
    "Krause's Cafe": ("Gruene / New Braunfels", "https://krausescafe.com/events/"),
    "Cave Without a Name": ("Boerne", "https://www.cavewithoutaname.com/event-calendar"),
    "Boerne Market Days": ("Boerne", "https://boernemarketdays.com/"),
}


def now_iso():
    return scraper.now_ct().isoformat(timespec="seconds")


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
        town, source = VENUE_META.get(venue, ("", ""))
        h = health.get(venue) or {}
        rows.append({
            "venue": venue,
            "town": h.get("town") or town,
            "source_url": h.get("source_url") or source,
            "status": h.get("status") or "unknown",
            "count": counts.get(venue, 0),
            "last_ok": h.get("last_ok"),
            "error": h.get("error"),
        })
    return rows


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
                           featured=?, created_at=? WHERE id=?"""
                    ),
                    values + (prev["id"],),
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
            town, source = VENUE_META.get(venue, ("", ""))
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
            "price": e["price"], "group": e.get("group_name") or e.get("group"),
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
