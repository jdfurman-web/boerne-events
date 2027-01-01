"""Shared event helpers: slugs, filters, ICS, and town labels."""
from __future__ import annotations

import datetime as dt
import hashlib
import re
import unicodedata
from urllib.parse import quote
from zoneinfo import ZoneInfo

CT = ZoneInfo("America/Chicago")

TOWNS = [
    ("Boerne", "Boerne"),
    ("Comfort", "Comfort"),
    ("Luckenbach", "Luckenbach"),
    ("Fredericksburg", "Fredericksburg"),
    ("Gruene / New Braunfels", "Gruene / New Braunfels"),
    ("Helotes", "Helotes"),
    ("Bandera", "Bandera"),
    ("North SA", "North SA"),
]

TOWN_SLUGS = {
    "boerne": "Boerne",
    "comfort": "Comfort",
    "luckenbach": "Luckenbach",
    "fredericksburg": "Fredericksburg",
    "gruene": "Gruene / New Braunfels",
    "new-braunfels": "Gruene / New Braunfels",
    "gruene-new-braunfels": "Gruene / New Braunfels",
    "helotes": "Helotes",
    "bandera": "Bandera",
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
    "Altstadt Brewery",
}


def today_ct():
    return dt.datetime.now(CT).date()


APOSTROPHE_RE = re.compile(r"[''`´’‘‛]")


def slugify(value: str) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    # Drop apostrophes so "Year's" and "Years" issue the same slug.
    text = APOSTROPHE_RE.sub("", text)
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


def normalize_artist_name(name: str) -> str:
    """Normalize act titles so 'Bo Phillips' and 'Bo Phillips Band' compare equal."""
    text = unicodedata.normalize("NFKD", str(name or ""))
    text = APOSTROPHE_RE.sub("", text)
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    text = text.replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+and\s+the\s+.*$", "", text)
    text = re.sub(r"\s+band$", "", text)
    return text.strip()


def event_start_key(event: dict) -> tuple:
    parsed = parse_event_time(event.get("time") or "")
    return parsed if parsed else ("", "")


def events_are_duplicates(left: dict, right: dict) -> bool:
    if (left.get("date") or "") != (right.get("date") or ""):
        return False
    if (left.get("venue") or "") != (right.get("venue") or ""):
        return False
    if event_start_key(left) != event_start_key(right):
        return False
    left_name = normalize_artist_name(left.get("act") or "")
    right_name = normalize_artist_name(right.get("act") or "")
    return bool(left_name) and left_name == right_name


def event_richness(event: dict) -> tuple:
    ticket = (event.get("ticket") or "").strip()
    source = (event.get("source") or "").strip()
    return (
        1 if (event.get("time") or "").strip() else 0,
        1 if ticket else 0,
        1 if ticket and ticket != source else 0,
        1 if (event.get("price") or "").strip() else 0,
        len(event.get("description") or ""),
        len(event.get("act") or ""),
    )


def merge_duplicate_events(primary: dict, secondary: dict) -> dict:
    winner = dict(primary)
    for field in ("time", "ticket", "source", "price", "description", "category", "area", "group"):
        if not (winner.get(field) or "").strip() and (secondary.get(field) or "").strip():
            winner[field] = secondary[field]
    if len(secondary.get("act") or "") > len(winner.get("act") or ""):
        winner["act"] = secondary["act"]
    return winner


def event_is_ended(event: dict, today: dt.date | None = None) -> bool:
    today = today or today_ct()
    if (event.get("status") or "") == "ended":
        return True
    date = event.get("date") or ""
    return bool(date) and date < today.isoformat()


ENDED_INDEX_DAYS = 30


def event_end_date(event: dict) -> dt.date | None:
    """Chicago calendar end date: stored end date, overnight end clock, else start date."""
    raw_end = (event.get("end_date") or event.get("endDate") or "").strip()
    if raw_end:
        try:
            return dt.date.fromisoformat(raw_end[:10])
        except ValueError:
            pass
    date_s = (event.get("date") or "").strip()
    try:
        day = dt.date.fromisoformat(date_s)
    except ValueError:
        return None
    end_raw = (event.get("end_time") or event.get("endTime") or "").strip()
    parsed_end = parse_event_time(end_raw) if end_raw else parse_event_end_time(event.get("time") or "")
    start_parsed = parse_event_time(event.get("time") or "")
    if parsed_end and start_parsed and parsed_end < start_parsed:
        return day + dt.timedelta(days=1)
    return day


def event_ended_noindex(event: dict, today: dt.date | None = None) -> bool:
    """Ended pages stay indexable for 30 Chicago days after the end/start date."""
    today = today or today_ct()
    if not event_is_ended(event, today):
        return False
    end = event_end_date(event)
    if end is None:
        return False
    return (today - end).days > ENDED_INDEX_DAYS


def town_for(event: dict) -> str:
    group = event.get("group") or event.get("group_name") or ""
    area = event.get("area") or ""
    if group in {t[0] for t in TOWNS}:
        return group
    if area == "Helotes" or group == "Helotes":
        return "Helotes"
    if area == "Bandera" or group == "Bandera":
        return "Bandera"
    if area == "Luckenbach" or group == "Luckenbach":
        return "Luckenbach"
    if (
        area == "Fredericksburg"
        or group == "Fredericksburg"
        or (area or "").startswith("Albert")
    ):
        return "Fredericksburg"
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


# Preferred public landing slug for each directory town. Gruene and New Braunfels
# share a group; /gruene is the first existing route for that section.
TOWN_PAGE_SLUGS = {
    "Boerne": "boerne",
    "Comfort": "comfort",
    "Luckenbach": "luckenbach",
    "Fredericksburg": "fredericksburg",
    "Gruene / New Braunfels": "gruene",
    "Helotes": "helotes",
    "Bandera": "bandera",
    "North SA": "north-sa",
}

MARKET_VENUE_KINDS = {"market", "shop", "shopping"}


def town_page_slug(town: str) -> str:
    """Return the existing town-page slug for a directory section."""
    return TOWN_PAGE_SLUGS.get(town) or town_slug(town)


def venue_directory_town(town: str = "", area: str = "") -> str:
    """Map a venue's stored town/area onto a nav town via town_for()."""
    return town_for({"group": town or "", "area": area or town or ""})


def venue_sort_name(name: str) -> str:
    """Alphabetical key that ignores a leading 'The '."""
    text = (name or "").strip()
    if text.lower().startswith("the "):
        text = text[4:].strip()
    return text.casefold()


def is_market_or_shop_venue(venue: str = "", kind: str = "", category: str = "") -> bool:
    """True when a venue is a market or shop rather than a music room."""
    for value in (kind, category):
        if (value or "").strip().lower() in MARKET_VENUE_KINDS:
            return True
    return False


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
    if event.get("venue") in {
        "Boerne Market Days",
        "Cibolo Farmers Market at Herff Farm",
        "Boerne Farmers Market",
        "Gruene Market Days",
        "New Braunfels Farmers Market",
        "Fredericksburg Trade Days",
        "Helotes MarketPlace",
        "Bandera Market Days",
    }:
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


def spotlight_weekend_bounds(today: dt.date) -> tuple[dt.date, dt.date]:
    """Upcoming Friday–Saturday window used only by homepage spotlight picks."""
    weekday = today.weekday()
    if weekday == 5:
        return today, today
    if weekday == 4:
        return today, today + dt.timedelta(days=1)
    days_until_friday = (4 - weekday) % 7
    friday = today + dt.timedelta(days=days_until_friday)
    return friday, friday + dt.timedelta(days=1)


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


TIME_RANGE_RE = re.compile(
    r"(\d{1,2}(?::\d{2})?\s*(?:am|pm)?)\s*(?:–|—|-|to)\s*(\d{1,2}(?::\d{2})?\s*(?:am|pm)?)",
    re.I,
)
CLOCK_PARTS_RE = re.compile(
    r"^(\d{1,2})(?::(\d{2}))?\s*(am|pm)?$",
    re.I,
)


def _clock_parts(text: str):
    match = CLOCK_PARTS_RE.fullmatch((text or "").strip().lower())
    if not match:
        return None
    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    if hour > 23 or minute > 59:
        return None
    return hour, minute, (match.group(3) or "")


def _clock_to_24(hour: int, minute: int, ampm: str):
    if ampm == "pm" and hour != 12:
        hour += 12
    elif ampm == "am" and hour == 12:
        hour = 0
    elif not ampm and hour > 23:
        return None
    if hour > 23:
        return None
    return hour, minute


def _parse_range_start(start_s: str, end_s: str):
    start = _clock_parts(start_s)
    if start is None:
        return None
    hour, minute, ampm = start
    if ampm:
        return _clock_to_24(hour, minute, ampm)
    end = _clock_parts(end_s)
    if end is None or not end[2]:
        if start_s.strip() and ":" in start_s:
            return hour, minute
        return None
    end_hour, end_minute, end_ampm = end
    candidate = _clock_to_24(hour, minute, end_ampm)
    end_clock = _clock_to_24(end_hour, end_minute, end_ampm)
    if candidate is None or end_clock is None:
        return None
    if candidate > end_clock:
        flipped = "am" if end_ampm == "pm" else "pm"
        return _clock_to_24(hour, minute, flipped)
    return candidate


def parse_event_time(time_s: str):
    raw = (time_s or "").strip().lower()
    if not raw or raw == "all day":
        return None
    # Prefer a show time after a slash: "Doors 2:30pm / 3:00pm"
    if "/" in raw:
        raw = raw.split("/")[-1].strip()
    raw = raw.replace("doors", "").strip()
    ranged = TIME_RANGE_RE.search(raw)
    if ranged:
        parsed = _parse_range_start(ranged.group(1), ranged.group(2))
        if parsed is not None:
            return parsed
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


def parse_event_end_time(time_s: str):
    """Return (hour, minute) for a stored end clock, or None when none is present."""
    raw = (time_s or "").strip()
    if not raw:
        return None
    match = TIME_RANGE_RE.search(raw)
    if not match:
        return None
    return parse_event_time(match.group(2).strip())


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


def format_issue_date(today: dt.date | None = None) -> str:
    today = today or today_ct()
    return today.strftime("%A, %B %-d, %Y")


def format_day_rule(date_s: str) -> str:
    try:
        d = dt.date.fromisoformat(date_s)
    except ValueError:
        return date_s
    return d.strftime("%A, %b %-d").upper()


def date_block(date_s: str) -> dict:
    try:
        d = dt.date.fromisoformat(date_s)
    except ValueError:
        return {"month": "", "day": date_s, "weekday": ""}
    return {
        "month": d.strftime("%b").upper(),
        "day": str(d.day),
        "weekday": d.strftime("%a").upper(),
    }


def display_title(event: dict) -> str:
    act = (event.get("act") or "").strip()
    if act:
        return act
    venue = (event.get("venue") or "").strip()
    category = (event.get("category") or "").strip()
    if category == "Music" and venue:
        return f"Live music at {venue}"
    if venue:
        return venue
    return "Hill Country event"


def city_for(event: dict) -> str:
    area = (event.get("area") or "").strip()
    if area.startswith("San Antonio"):
        return "San Antonio"
    if area:
        return area
    return town_for(event)


GENERIC_ACT = re.compile(
    r"^(live music(\s+with|\s+at)?|music|karaoke night|dart tournament|texas hold)",
    re.I,
)

# Bar-night / filler titles that should not auto-fill homepage spotlight slots.
# Word boundaries keep benign band names from matching on substrings.
SPOTLIGHT_FILLER_RE = re.compile(
    r"""
    \bwatch\s+part(?:y|ies)\b
    | \bdarts?\b
    | \bpoker\b
    | \b(?:texas\s+)?hold\s*['’]?\s*em\b
    | \bkaraoke\b
    | \btrivia\b
    | \bbingo\b
    | \bopen[-\s]?mic\b
    | \bpool\s+tournament\b
    | \b(?:8|9)[-\s]?ball\b
    | \bbilliards?\s+tournament\b
    | \bcornhole(?:\s+tournaments?)?\b
    """,
    re.I | re.VERBOSE,
)

# Pickers' circles stay on the calendar, but never auto-fill homepage
# standout/spotlight slots. Match typos such as "Picckers" from venue feeds.
PICKERS_CIRCLE_RE = re.compile(
    r"\b(?:open\s+|acoustic\s+)?pic+k+ers?(?:['’]s)?\s+circle\b|\bpickers?\s+circle\b",
    re.I,
)

# Generic Dodging Duck series titles stay on the calendar, but never auto-fill
# homepage standout/spotlight slots unless the listing names a performer.
DUCK_GENERIC_TITLE_RE = re.compile(
    r"^(?:live\s+at\s+(?:the\s+)?duck|"
    r"live\s+music\s+at\s+(?:the\s+)?dodging\s+duck(?:\s+brewhaus)?)$",
    re.I,
)

FLAGSHIP_VENUES = {
    "Gruene Hall",
    "John T. Floore's Country Store",
    "Krause's Cafe",
    "Sam's Burger Joint",
    "Singing Water Vineyards",
}

# Farmers markets stay on the calendar, but never auto-fill homepage
# standout/spotlight slots.
SPOTLIGHT_EXCLUDED_VENUES = {
    "Cibolo Farmers Market at Herff Farm",
    "Boerne Farmers Market",
    "Gruene Market Days",
    "New Braunfels Farmers Market",
    "Fredericksburg Trade Days",
    "Helotes MarketPlace",
    "Bandera Market Days",
}

FREE_ROAM_VENUE_RE = re.compile(r"^free\s+roam\s+brewing(?:\s+company)?$", re.I)


def _spotlight_text(event: dict) -> str:
    return " ".join(
        part for part in ((event.get("act") or "").strip(), (event.get("title") or "").strip()) if part
    )


def _pickers_circle_text(event: dict) -> str:
    return " ".join(
        part for part in (
            (event.get("act") or "").strip(),
            (event.get("title") or "").strip(),
            (event.get("description") or "").strip(),
        ) if part
    )


def _is_pickers_circle(event: dict) -> bool:
    return bool(PICKERS_CIRCLE_RE.search(_pickers_circle_text(event)))


def _is_generic_duck_title(event: dict) -> bool:
    for part in ((event.get("act") or "").strip(), (event.get("title") or "").strip()):
        if part and DUCK_GENERIC_TITLE_RE.match(part):
            return True
    return False


def _is_josabis_community_night(event: dict) -> bool:
    """Josabi's comedy/bingo nights stay listed, but never auto-fill spotlight."""
    if (event.get("venue") or "") != "Josabi's":
        return False
    if (event.get("category") or "") == "Community":
        return True
    blob = " ".join(
        part for part in (
            (event.get("act") or "").strip(),
            (event.get("title") or "").strip(),
            (event.get("description") or "").strip(),
        ) if part
    )
    return bool(re.search(r"\b(?:comedy|bingo|old\s+town)\b", blob, re.I))


def _is_spotlight_filler(event: dict) -> bool:
    """True when an event looks like bar-night filler rather than a standout show."""
    if (event.get("venue") or "") in SPOTLIGHT_EXCLUDED_VENUES:
        return True
    if _is_pickers_circle(event):
        return True
    if _is_generic_duck_title(event):
        return True
    if _is_josabis_community_night(event):
        return True
    return bool(SPOTLIGHT_FILLER_RE.search(_spotlight_text(event)))


def _is_free_roam_venue(venue: str) -> bool:
    return bool(FREE_ROAM_VENUE_RE.search((venue or "").strip()))


def _spotlight_score(event: dict) -> int:
    act = (event.get("act") or "").strip()
    named = 1 if act and not GENERIC_ACT.search(act) else 0
    ticketed = 1 if (event.get("ticket") or "").strip() else 0
    music = 1 if is_music(event) else 0
    featured = 1 if event.get("featured") else 0
    flagship = 1 if (event.get("venue") or "") in FLAGSHIP_VENUES else 0
    return featured * 32 + named * 16 + music * 8 + ticketed * 4 + flagship * 2


def _spotlight_sort_key(event: dict):
    return (-_spotlight_score(event), event.get("date") or "9999-99-99", event.get("slug") or "")


def _event_is_upcoming(event: dict, today: dt.date) -> bool:
    date = event.get("date") or ""
    return bool(date) and date >= today.isoformat()


def weekend_spotlight(upcoming, featured=None, today=None, limit=3):
    """Pick a balanced editorial row: Featured Picks, Free Roam, then Fri–Sat/top events."""
    today = today or today_ct()
    featured = list(featured or [])
    upcoming = list(upcoming or [])
    picked = []
    seen = set()
    used_venues = set()

    def add(event, *, force=False):
        slug = event.get("slug") or id(event)
        if slug in seen:
            return False
        venue = event.get("venue") or ""
        if not force and venue and venue in used_venues and len(picked) < limit:
            return False
        seen.add(slug)
        if venue:
            used_venues.add(venue)
        picked.append(event)
        return True

    for event in featured:
        add(event, force=True)
        if len(picked) >= limit:
            return picked[:limit]

    non_filler = [
        event for event in upcoming
        if _event_is_upcoming(event, today) and not _is_spotlight_filler(event)
    ]

    already_free_roam = any(_is_free_roam_venue(event.get("venue") or "") for event in picked)
    if not already_free_roam and len(picked) < limit:
        free_roam = [event for event in non_filler if _is_free_roam_venue(event.get("venue") or "")]
        if free_roam:
            soonest = min(event.get("date") or "9999-99-99" for event in free_roam)
            same_day = [event for event in free_roam if (event.get("date") or "") == soonest]
            same_day.sort(
                key=lambda event: (
                    0 if is_music(event) else 1,
                    -_spotlight_score(event),
                    event.get("date") or "9999-99-99",
                    event.get("slug") or "",
                )
            )
            add(same_day[0])
            if len(picked) >= limit:
                return picked[:limit]

    start, end = spotlight_weekend_bounds(today)
    fri_sat = [
        event for event in non_filler
        if start.isoformat() <= (event.get("date") or "") <= end.isoformat()
    ]
    pools = [fri_sat, non_filler]
    for pool in pools:
        ranked = sorted(pool, key=_spotlight_sort_key)
        for event in ranked:
            add(event)
            if len(picked) >= limit:
                return picked[:limit]
        for event in ranked:
            add(event, force=True)
            if len(picked) >= limit:
                return picked[:limit]
    return picked[:limit]


def public_event_record(event: dict, base_url: str) -> dict:
    slug = event.get("slug") or ""
    page = f"{base_url.rstrip('/')}/event/{slug}" if slug else base_url.rstrip("/") + "/"
    ticket = safe_http_url(event.get("ticket") or "")
    source = safe_http_url(event.get("source") or "")
    return {
        "slug": slug,
        "title": display_title(event),
        "date": event.get("date") or "",
        "time": event.get("time") or "",
        "venue": event.get("venue") or "",
        "city": city_for(event),
        "town": town_for(event),
        "category": event.get("category") or "",
        "price": event.get("price") or "",
        "url": page,
        "event_url": ticket or source,
        "featured": bool(event.get("featured")),
        "description": event.get("description") or "",
        "ics_url": f"{page}.ics" if slug else "",
    }


def safe_http_url(value: str) -> str:
    url = (value or "").strip()
    if url.startswith("https://") or url.startswith("http://"):
        return url
    return ""


def google_maps_url(venue: str, address: str) -> str:
    query = quote(f"{venue}, {address}", safe="")
    return f"https://www.google.com/maps/search/?api=1&query={query}"


def apple_maps_url(venue: str, address: str) -> str:
    query = quote(f"{venue}, {address}", safe="")
    return f"https://maps.apple.com/?q={query}"


def waze_url(address: str) -> str:
    query = quote(address, safe="")
    return f"https://waze.com/ul?q={query}&navigate=yes"
