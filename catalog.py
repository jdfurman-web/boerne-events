"""Shared event helpers: slugs, filters, ICS, and town labels."""
from __future__ import annotations

import datetime as dt
import hashlib
import re
import unicodedata
from zoneinfo import ZoneInfo

CT = ZoneInfo("America/Chicago")

TOWNS = [
    ("Boerne", "Boerne"),
    ("Comfort", "Comfort"),
    ("Gruene / New Braunfels", "Gruene / New Braunfels"),
    ("Helotes", "Helotes"),
    ("North SA", "North SA"),
]

TOWN_SLUGS = {
    "boerne": "Boerne",
    "comfort": "Comfort",
    "gruene": "Gruene / New Braunfels",
    "new-braunfels": "Gruene / New Braunfels",
    "gruene-new-braunfels": "Gruene / New Braunfels",
    "helotes": "Helotes",
    "north-sa": "North SA",
}

WHEN_CHIPS = [
    ("tonight", "Tonight"),
    ("weekend", "This Weekend"),
    ("free", "Free"),
    ("music", "Live Music"),
    ("family", "Family"),
    ("markets", "Markets"),
    ("wine", "Wine & Brew"),
]

FAMILY_HINTS = (
    "family", "kids", "kid ", "children", "market days", "farmers market",
    "makers market", "story", "all ages",
)
WINE_HINTS = (
    "wine", "vineyard", "winery", "brew", "beer", "tasting", "biergarten",
)
WINE_VENUES = {
    "Singing Water Vineyards",
    "Bending Branch Winery",
    "Free Roam Brewing Company",
    "Krause's Cafe",
}


def today_ct():
    return dt.datetime.now(CT).date()


def slugify(value: str) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = text.encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return text or "event"


def event_slug(date: str, venue: str, act: str, used: set[str] | None = None) -> str:
    base = f"{date}-{slugify(venue)}-{slugify(act)}"[:110].strip("-")
    slug = base
    n = 2
    used = used if used is not None else set()
    while slug in used:
        slug = f"{base}-{n}"
        n += 1
    used.add(slug)
    return slug


def town_for(event: dict) -> str:
    group = event.get("group") or event.get("group_name") or ""
    area = event.get("area") or ""
    if group in {t[0] for t in TOWNS}:
        return group
    if area == "Helotes" or group == "Helotes":
        return "Helotes"
    if area == "Boerne":
        return "Boerne"
    if area == "Comfort":
        return "Comfort"
    if area in ("Gruene", "New Braunfels") or "Gruene" in group or "New Braunfels" in group:
        return "Gruene / New Braunfels"
    if "San Antonio" in area or "Pearl" in area or "North" in group or "Hill Country" in group:
        return "North SA"
    return group or area or "Hill Country"


def town_slug(town: str) -> str:
    return slugify(town)


def is_free(event: dict) -> bool:
    price = (event.get("price") or "").strip().lower()
    return price == "free" or price.startswith("free")


def is_music(event: dict) -> bool:
    return (event.get("category") or "") == "Music"


def is_market(event: dict) -> bool:
    return (event.get("category") or "") == "Festival/Market"


def is_family(event: dict) -> bool:
    blob = " ".join([
        event.get("act") or "",
        event.get("category") or "",
        event.get("venue") or "",
        event.get("description") or "",
    ]).lower()
    if event.get("venue") == "Boerne Market Days":
        return True
    if (event.get("category") or "") == "Festival/Market":
        return True
    return any(h in blob for h in FAMILY_HINTS)


def is_wine(event: dict) -> bool:
    if event.get("venue") in WINE_VENUES:
        return True
    blob = " ".join([
        event.get("act") or "",
        event.get("venue") or "",
        event.get("description") or "",
    ]).lower()
    return any(h in blob for h in WINE_HINTS)


def weekend_bounds(today: dt.date) -> tuple[dt.date, dt.date]:
    # Monday=0 ... Sunday=6. Weekend is Saturday–Sunday of the current week,
    # or today if today is already Sunday.
    weekday = today.weekday()
    if weekday == 6:
        return today, today
    saturday = today + dt.timedelta(days=(5 - weekday) % 7)
    sunday = saturday + dt.timedelta(days=1)
    return saturday, sunday


def matches_when(event: dict, when: str, today: dt.date | None = None) -> bool:
    today = today or today_ct()
    date = event.get("date") or ""
    if when == "tonight":
        return date == today.isoformat()
    if when == "weekend":
        start, end = weekend_bounds(today)
        return start.isoformat() <= date <= end.isoformat()
    if when == "free":
        return is_free(event)
    if when == "music":
        return is_music(event)
    if when == "family":
        return is_family(event)
    if when == "markets":
        return is_market(event)
    if when == "wine":
        return is_wine(event)
    return True


def filter_events(events, *, when="", town="", q="", today=None):
    today = today or today_ct()
    town_name = TOWN_SLUGS.get((town or "").strip().lower(), "")
    if town and not town_name:
        # Allow passing the display label directly.
        town_name = town if town in {t[0] for t in TOWNS} else ""
    needle = (q or "").strip().lower()
    out = []
    for event in events:
        if (event.get("date") or "") < today.isoformat():
            continue
        if when and not matches_when(event, when, today):
            continue
        if town_name and town_for(event) != town_name:
            continue
        if needle:
            blob = " ".join([
                event.get("act") or "",
                event.get("venue") or "",
                event.get("area") or "",
                event.get("category") or "",
                event.get("description") or "",
                town_for(event),
            ]).lower()
            if needle not in blob:
                continue
        out.append(event)
    return out


def parse_event_time(time_s: str):
    raw = (time_s or "").strip().lower()
    if not raw or raw == "all day":
        return None
    # Prefer a show time after a slash: "Doors 2:30pm / 3:00pm"
    if "/" in raw:
        raw = raw.split("/")[-1].strip()
    raw = raw.replace("doors", "").strip()
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)", raw)
    if not m:
        m = re.search(r"(\d{1,2}):(\d{2})", raw)
        if not m:
            return None
        hour, minute = int(m.group(1)), int(m.group(2))
        return hour, minute
    hour = int(m.group(1))
    minute = int(m.group(2) or 0)
    ampm = m.group(3)
    if ampm == "pm" and hour != 12:
        hour += 12
    if ampm == "am" and hour == 12:
        hour = 0
    return hour, minute


def ics_escape(value: str) -> str:
    return (
        str(value or "")
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def event_ics(event: dict, page_url: str) -> str:
    date = event["date"]
    parsed = parse_event_time(event.get("time") or "")
    uid = hashlib.sha1(event["slug"].encode("utf-8")).hexdigest() + "@hillcountrybeat.com"
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Hill Country Beat//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:{stamp}",
        f"SUMMARY:{ics_escape(event.get('act') or 'Event')}",
        f"LOCATION:{ics_escape(event.get('venue') or '')}",
        f"DESCRIPTION:{ics_escape((event.get('description') or event.get('act') or '') + ' ' + page_url)}",
        f"URL:{page_url}",
    ]
    if parsed:
        hour, minute = parsed
        start = dt.datetime.fromisoformat(date).replace(hour=hour, minute=minute)
        end = start + dt.timedelta(hours=2)
        lines.append(f"DTSTART;TZID=America/Chicago:{start.strftime('%Y%m%dT%H%M%S')}")
        lines.append(f"DTEND;TZID=America/Chicago:{end.strftime('%Y%m%dT%H%M%S')}")
    else:
        day = date.replace("-", "")
        nxt = (dt.date.fromisoformat(date) + dt.timedelta(days=1)).strftime("%Y%m%d")
        lines.append(f"DTSTART;VALUE=DATE:{day}")
        lines.append(f"DTEND;VALUE=DATE:{nxt}")
    lines.extend(["END:VEVENT", "END:VCALENDAR", ""])
    return "\r\n".join(lines)


def format_pretty_date(date_s: str) -> str:
    try:
        d = dt.date.fromisoformat(date_s)
    except ValueError:
        return date_s
    return d.strftime("%A, %B %-d, %Y")


def safe_http_url(value: str) -> str:
    url = (value or "").strip()
    if url.startswith("https://") or url.startswith("http://"):
        return url
    return ""
