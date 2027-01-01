"""Published venue pages: slugs, matching, copy, photos, and nearby rooms."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import pathlib
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import catalog
import db
import seo
import store

log = logging.getLogger("hillcountrybeat")

BASE = pathlib.Path(__file__).parent
STATIC = BASE / "static"
LAUNCH_DATE = "2027-01-01"
PAGE_SIZE = 60
PAST_DAYS = 30
PAST_LIMIT = 5
WEEKEND_LIMIT = 5
NEARBY_LIMIT = 4
NEARBY_EMPTY_LIMIT = 3
TITLE_SOFT_LIMIT = 70

# First-wave published venues. Later rollouts add names here.
FIRST_WAVE = (
    "Gruene Hall",
    "Luckenbach Texas",
    "11th Street Cowboy Bar",
    "Crossroads Saloon",
    "The Pearl",
    "Singing Water Vineyards",
    "Sam's Burger Joint",
    "Krause's Cafe",
    "The Dodging Duck Brewhaus",
    "Hondo's on Main",
    "Free Roam Brewing Company",
)

# Display town used in titles, breadcrumbs, and meta. Postal city stays in the address.
VENUE_TOWNS = {
    "Gruene Hall": "Gruene",
    "Luckenbach Texas": "Luckenbach",
    "11th Street Cowboy Bar": "Bandera",
    "Crossroads Saloon": "Fredericksburg",
    "The Pearl": "San Antonio",
    "Singing Water Vineyards": "Comfort",
    "Sam's Burger Joint": "San Antonio",
    "Krause's Cafe": "New Braunfels",
    "The Dodging Duck Brewhaus": "Boerne",
    "Hondo's on Main": "Fredericksburg",
    "Free Roam Brewing Company": "Boerne",
}

VENUE_AREAS = {
    "Gruene Hall": "Gruene",
    "Luckenbach Texas": "Luckenbach",
    "11th Street Cowboy Bar": "Bandera",
    "Crossroads Saloon": "Fredericksburg",
    "The Pearl": "San Antonio",
    "Singing Water Vineyards": "Comfort",
    "Sam's Burger Joint": "San Antonio",
    "Krause's Cafe": "New Braunfels",
    "The Dodging Duck Brewhaus": "Boerne",
    "Hondo's on Main": "Fredericksburg",
    "Free Roam Brewing Company": "Boerne",
}

PLACE_SCHEMA_VENUES = {"The Pearl"}
MARKET_TITLE_VENUES = set()

# Extra stored names that should count as this venue. Empty until a rename is recorded.
VENUE_ALIASES: dict[str, tuple[str, ...]] = {
    "Free Roam Brewing Company": (
        "Free Roam Brewing",
        "Free Roam Brewing Co.",
        "Free Roam Brewing Co",
    ),
}

# URL aliases that 301 to the canonical slug.
SLUG_ALIASES = {
    "luckenbach": "luckenbach-texas",
    "sam-s-burger-joint": "sams-burger-joint",
    "krause-s-cafe": "krauses-cafe",
    "hondo-s-on-main": "hondos-on-main",
    "free-roam-brewing": "free-roam-brewing-company",
}

# Town pages that now live on a venue URL.
TOWN_VENUE_REDIRECTS = {
    "luckenbach": "Luckenbach Texas",
}

TOWN_GROUPS = {
    "Gruene": "Gruene / New Braunfels",
    "New Braunfels": "Gruene / New Braunfels",
    "Luckenbach": "Luckenbach",
    "Bandera": "Bandera",
    "Fredericksburg": "Fredericksburg",
    "San Antonio": "North SA",
    "Comfort": "Comfort",
    "Boerne": "Boerne",
}

ADJACENT_GROUPS = {
    "Luckenbach": ("Fredericksburg",),
    "Fredericksburg": ("Luckenbach",),
    "Boerne": ("Comfort", "Helotes"),
    "Comfort": ("Boerne", "Fredericksburg"),
    "Helotes": ("Boerne", "North SA"),
    "North SA": ("Helotes", "Boerne"),
    "Bandera": ("Boerne", "Helotes"),
    "Gruene / New Braunfels": ("San Antonio",),
}

_SLUG_CACHE: dict[str, str] = {}
_NAME_BY_SLUG: dict[str, str] = {}


def reset_slug_cache() -> None:
    _SLUG_CACHE.clear()
    _NAME_BY_SLUG.clear()


def published_names() -> tuple[str, ...]:
    return FIRST_WAVE


def is_published(venue: str) -> bool:
    return (venue or "") in FIRST_WAVE


def default_slug(venue: str) -> str:
    return catalog.slugify(venue)


def _history_key(kind: str, value: str) -> str:
    return f"venue:{kind}:{value}"


def _history_matches(row, *, canonical_slug="", redirect_to="", venue="") -> bool:
    if not row:
        return False
    if canonical_slug and (row.get("canonical_slug") or "") != canonical_slug:
        return False
    if redirect_to and (row.get("redirect_to") or "") != redirect_to:
        return False
    if venue and (row.get("venue") or "") != venue:
        return False
    return True


def _ensure_slug_row(key: str, *, canonical_slug="", redirect_to="", venue="", town="") -> None:
    row = db.query_one("SELECT * FROM slug_history WHERE slug = ?", (key,))
    if _history_matches(row, canonical_slug=canonical_slug, redirect_to=redirect_to, venue=venue):
        return
    store.record_slug(
        key,
        canonical_slug=canonical_slug,
        redirect_to=redirect_to,
        venue=venue,
        town=town,
    )


def load_published_slugs() -> None:
    """Fill the in-memory slug maps from storage or defaults. Never writes."""
    if _SLUG_CACHE and _NAME_BY_SLUG:
        return
    reset_slug_cache()
    for venue in FIRST_WAVE:
        slug = default_slug(venue)
        try:
            row = db.query_one("SELECT * FROM slug_history WHERE slug = ?", (_history_key("page", venue),))
        except Exception:
            row = None
        if row and (row.get("canonical_slug") or "").strip():
            slug = row["canonical_slug"].strip()
        _SLUG_CACHE[venue] = slug
        _NAME_BY_SLUG[slug] = venue


def persist_published_slugs() -> None:
    """Issue each published slug once so a later display-name change keeps the URL."""
    reset_slug_cache()
    for venue in FIRST_WAVE:
        key = _history_key("page", venue)
        row = db.query_one("SELECT * FROM slug_history WHERE slug = ?", (key,))
        slug = ""
        if row:
            slug = (row.get("canonical_slug") or "").strip()
        if not slug:
            slug = default_slug(venue)
            _ensure_slug_row(
                key,
                canonical_slug=slug,
                redirect_to=f"/venues/{slug}",
                venue=venue,
                town=VENUE_TOWNS.get(venue) or "",
            )
        _SLUG_CACHE[venue] = slug
        _NAME_BY_SLUG[slug] = venue
        _ensure_slug_row(
            _history_key("slug", slug),
            canonical_slug=slug,
            redirect_to=f"/venues/{slug}",
            venue=venue,
            town=VENUE_TOWNS.get(venue) or "",
        )
        for alias in _url_aliases_for(venue, slug):
            _ensure_slug_row(
                _history_key("alias", alias),
                canonical_slug=slug,
                redirect_to=f"/venues/{slug}",
                venue=venue,
                town=VENUE_TOWNS.get(venue) or "",
            )


def _url_aliases_for(venue: str, slug: str) -> list[str]:
    aliases = []
    for alias, target in SLUG_ALIASES.items():
        if target == slug:
            aliases.append(alias)
    apostrophe = re.sub(r"[^a-zA-Z0-9]+", "-", (venue or "").lower()).strip("-")
    if apostrophe and apostrophe != slug:
        aliases.append(apostrophe)
    return aliases


def slug_for(venue: str) -> str:
    name = (venue or "").strip()
    if not name:
        return ""
    if name in _SLUG_CACHE:
        return _SLUG_CACHE[name]
    if name not in FIRST_WAVE:
        canonical = canonical_venue_name(name)
        if canonical and canonical != name:
            return slug_for(canonical)
        return ""
    try:
        load_published_slugs()
    except Exception:
        return default_slug(name)
    return _SLUG_CACHE.get(name) or default_slug(name)


def page_path(venue: str, page: int = 1) -> str:
    slug = slug_for(venue)
    if not slug:
        return ""
    if page and page > 1:
        return f"/venues/{slug}/page/{page}"
    return f"/venues/{slug}"


def venue_page_href(venue: str) -> str:
    if not is_published(venue) and not canonical_venue_name(venue):
        return ""
    return page_path(canonical_venue_name(venue) or venue)


def town_href(slug: str, keep_filters: bool = False) -> str:
    keep_filters = bool(keep_filters)
    raw = (slug or "").strip().strip("/")
    venue = TOWN_VENUE_REDIRECTS.get(raw)
    if venue and is_published(venue) and not keep_filters:
        return page_path(venue)
    return f"/{raw}" if raw else "/"


def canonical_venue_name(venue: str) -> str:
    name = (venue or "").strip()
    if name in FIRST_WAVE:
        return name
    lowered = name.casefold()
    for published in FIRST_WAVE:
        if published.casefold() == lowered:
            return published
        for alias in VENUE_ALIASES.get(published) or ():
            if alias.casefold() == lowered:
                return published
    return ""


def match_names(venue: str) -> set[str]:
    name = canonical_venue_name(venue) or (venue or "").strip()
    names = {name} if name else set()
    names.update(VENUE_ALIASES.get(name) or ())
    return {item for item in names if item}


def event_belongs(event: dict, venue: str) -> bool:
    stored = (event.get("venue") or "").strip()
    return stored in match_names(venue)


def known_venue_for_slug(slug: str) -> str:
    raw = (slug or "").strip().strip("/")
    if not raw:
        return ""
    if raw in _NAME_BY_SLUG:
        return _NAME_BY_SLUG[raw]
    try:
        load_published_slugs()
    except Exception:
        pass
    if raw in _NAME_BY_SLUG:
        return _NAME_BY_SLUG[raw]
    try:
        history = db.query_one("SELECT * FROM slug_history WHERE slug = ?", (_history_key("alias", raw),))
        if history and history.get("venue") in FIRST_WAVE:
            return history["venue"]
        history = db.query_one("SELECT * FROM slug_history WHERE slug = ?", (_history_key("slug", raw),))
        if history and history.get("venue") in FIRST_WAVE:
            return history["venue"]
    except Exception:
        pass
    target = SLUG_ALIASES.get(raw)
    if target:
        return _NAME_BY_SLUG.get(target) or known_venue_for_slug(target)
    return ""


def unpublished_known_slug(slug: str) -> bool:
    raw = (slug or "").strip().strip("/")
    if not raw or known_venue_for_slug(raw):
        return False
    for venue in store.VENUE_META:
        if default_slug(venue) == raw:
            return True
        apostrophe = re.sub(r"[^a-zA-Z0-9]+", "-", venue.lower()).strip("-")
        if apostrophe == raw:
            return True
    return False


def resolve_slug(slug: str):
    """Return ('page', venue), ('redirect', path), or ('missing', None)."""
    raw = (slug or "").strip().strip("/")
    if not raw:
        return "missing", None
    venue = known_venue_for_slug(raw)
    if venue:
        canonical = slug_for(venue)
        if raw != canonical:
            return "redirect", f"/venues/{canonical}"
        return "page", venue
    return "missing", None


def record_public_redirects() -> None:
    persist_published_slugs()
    for venue in FIRST_WAVE:
        slug = slug_for(venue)
        _ensure_slug_row(
            _history_key("legacy-venue", slug),
            canonical_slug=slug,
            redirect_to=f"/venues/{slug}",
            venue=venue,
        )
        _ensure_slug_row(
            _history_key("search", venue.casefold()),
            canonical_slug=slug,
            redirect_to=f"/venues/{slug}",
            venue=venue,
        )
        for alias in VENUE_ALIASES.get(venue) or ():
            _ensure_slug_row(
                _history_key("search", alias.casefold()),
                canonical_slug=slug,
                redirect_to=f"/venues/{slug}",
                venue=venue,
            )
    _ensure_slug_row(
        _history_key("town", "luckenbach"),
        canonical_slug=slug_for("Luckenbach Texas"),
        redirect_to=page_path("Luckenbach Texas"),
        venue="Luckenbach Texas",
        town="Luckenbach",
    )
    store.rewrite_stored_venue_redirects()


def lookup_recorded_redirect(key: str) -> str:
    row = db.query_one("SELECT * FROM slug_history WHERE slug = ?", (key,))
    if not row:
        return ""
    return (row.get("redirect_to") or "").strip()


def venue_for_search_query(q: str) -> str:
    needle = (q or "").strip()
    if not needle:
        return ""
    recorded = lookup_recorded_redirect(_history_key("search", needle.casefold()))
    if recorded:
        venue = known_venue_for_slug(recorded.rsplit("/", 1)[-1])
        if venue:
            return venue
    return canonical_venue_name(needle)


def redirect_search_path(q: str, page: int = 1) -> str:
    venue = venue_for_search_query(q)
    if not venue:
        return ""
    upcoming = upcoming_for_venue(venue)
    pages = max(1, (len(upcoming) + PAGE_SIZE - 1) // PAGE_SIZE) if upcoming else 1
    try:
        page_num = int(page or 1)
    except (TypeError, ValueError):
        page_num = 1
    if page_num < 1:
        page_num = 1
    if page_num > pages:
        page_num = pages
    return page_path(venue, page=page_num)


def keep_tracking_params(query: str) -> str:
    kept = []
    for key, value in parse_qsl((query or "").lstrip("?"), keep_blank_values=False):
        if key.lower().startswith("utm_") and value:
            kept.append((key, value))
    return urlencode(kept)


def strip_utm_query(query: str) -> str:
    kept = []
    for key, value in parse_qsl((query or "").lstrip("?"), keep_blank_values=False):
        if key.lower().startswith("utm_"):
            continue
        if value:
            kept.append((key, value))
    return urlencode(kept)


def with_tracking(path: str, query: str) -> str:
    """Carry this request's utm_* params. Drop q and page once they are in the path."""
    extra = keep_tracking_params(query)
    if not extra:
        return path.split("?")[0]
    return path.split("?")[0] + "?" + extra


def display_town(venue: str) -> str:
    return VENUE_TOWNS.get(venue) or (store.venue_record(venue).get("town") or "")


def town_group(venue: str) -> str:
    town = display_town(venue)
    return TOWN_GROUPS.get(town) or store.venue_record(venue).get("town") or town


def landing_slug(venue: str) -> str:
    if venue == "Luckenbach Texas":
        return ""
    event = {
        "venue": venue,
        "area": VENUE_AREAS.get(venue) or "",
        "group": town_group(venue),
        "group_name": town_group(venue),
    }
    return seo.landing_slug_for(event)


def landing_label(venue: str) -> str:
    slug = landing_slug(venue)
    page = seo.town_page(slug) if slug else None
    if page:
        return page["label"]
    return display_town(venue)


def schema_type(venue: str) -> str:
    if venue in PLACE_SCHEMA_VENUES:
        return "Place"
    kind = (store.venue_record(venue).get("kind") or "").strip()
    if kind in {"market", "shop"} or venue in MARKET_TITLE_VENUES:
        return "Place"
    return "MusicVenue"


def parse_address_parts(address: str) -> dict:
    parsed = seo.parse_postal_address(address)
    return {
        "street": parsed.get("streetAddress") or "",
        "city": parsed.get("addressLocality") or "",
        "region": parsed.get("addressRegion") or "TX",
        "postal": parsed.get("postalCode") or "",
    }


def intro_sentence(venue: str) -> str:
    place = store.venue_record(venue)
    address = (place.get("address") or "").strip()
    town = display_town(venue)
    parts = parse_address_parts(address)
    if parts["street"] and parts["city"] and parts["postal"]:
        sentence = f"{venue} is at {parts['street']}, {parts['city']}, TX {parts['postal']}"
        if town and town.casefold() != parts["city"].casefold():
            sentence += f", in {town}"
        return sentence + "."
    if town:
        return f"{venue} is in {town}, Texas."
    return ""


def schedule_year(events, today: dt.date | None = None) -> int:
    today = today or catalog.today_ct()
    year = today.year
    if today.month == 12:
        upcoming_years = []
        for event in events or []:
            date_s = event.get("date") or ""
            try:
                upcoming_years.append(dt.date.fromisoformat(date_s).year)
            except ValueError:
                continue
        if upcoming_years and all(item == year + 1 for item in upcoming_years):
            return year + 1
    return year


def page_title(venue: str, *, year: int, page: int = 1, market: bool = False) -> str:
    if market:
        core = f"{venue} {year} Schedule"
        title = f"{core} | Dates & Events | Hill Country Beat"
    else:
        core = f"{venue} Schedule {year}"
        title = f"{core} | Live Music Calendar | Hill Country Beat"
        if len(title) > TITLE_SOFT_LIMIT:
            title = f"{core} | Hill Country Beat"
        if len(title) > TITLE_SOFT_LIMIT:
            title = core
    if page and page > 1:
        marker = " | Page "
        if marker not in title:
            if " | " in title:
                head, tail = title.split(" | ", 1)
                title = f"{head} | Page {page} | {tail}"
            else:
                title = f"{title} | Page {page}"
    return title


def meta_description(venue: str, *, empty: bool = False, page: int = 1) -> str:
    town = display_town(venue)
    if empty:
        place = store.venue_record(venue)
        parts = parse_address_parts(place.get("address") or "")
        if parts["street"] and parts["city"]:
            return (
                f"{venue} is at {parts['street']}, {parts['city']}, TX. "
                "No shows are listed right now. Find directions and upcoming events at nearby Hill Country venues."
            )
        return (
            f"{venue} is in {town or 'the Texas Hill Country'}, TX. "
            "No shows are listed right now. Find directions and upcoming events at nearby Hill Country venues."
        )
    city = town or "the Texas Hill Country"
    text = (
        f"See the {venue} schedule for upcoming live music and events in {city}, TX. "
        "Find dates, show times, prices and this weekend's lineup."
    )
    if page and page > 1:
        return f"{text} Page {page}."
    return text


def h1_text(venue: str) -> str:
    return f"{venue} Schedule and Upcoming Shows"


def sort_events(events) -> list[dict]:
    def key(event):
        parsed = catalog.parse_event_time(event.get("time") or "")
        missing = 1 if parsed is None else 0
        clock = parsed if parsed else (99, 99)
        return (
            event.get("date") or "9999-99-99",
            missing,
            clock,
            catalog.display_title(event).casefold(),
            event.get("slug") or "",
        )

    return sorted(events or [], key=key)


def upcoming_for_venue(venue: str, today=None) -> list[dict]:
    today = today or catalog.today_ct()
    rows = [event for event in store.upcoming_events(today) if event_belongs(event, venue)]
    return sort_events(_dedupe(rows))


def past_for_venue(venue: str, today=None, *, days: int = PAST_DAYS, limit: int = PAST_LIMIT) -> list[dict]:
    today = today or catalog.today_ct()
    start = (today - dt.timedelta(days=days)).isoformat()
    cutoff = today.isoformat()
    names = match_names(venue)
    if not names:
        return []
    placeholders = ",".join("?" for _ in names)
    rows = db.query(
        f"""SELECT * FROM events
            WHERE status IN ('live', 'ended')
              AND date < ?
              AND date >= ?
              AND venue IN ({placeholders})
            ORDER BY date DESC, time DESC, act DESC""",
        (cutoff, start, *sorted(names)),
    )
    events = [_row for _row in (store._row_event(row) for row in rows)]
    events = _dedupe(events)
    events.sort(key=lambda event: (event.get("date") or "", event.get("time") or "", event.get("act") or ""), reverse=True)
    return events[:limit]


def _dedupe(events) -> list[dict]:
    kept = []
    for event in events or []:
        duplicate = next((row for row in kept if catalog.events_are_duplicates(row, event)), None)
        if duplicate is None:
            kept.append(event)
            continue
        if catalog.event_richness(event) > catalog.event_richness(duplicate):
            kept[kept.index(duplicate)] = catalog.merge_duplicate_events(event, duplicate)
    return kept


def venue_weekend_bounds(today: dt.date) -> tuple[dt.date, dt.date]:
    """Friday–Sunday window in America/Chicago, leading with Friday."""
    weekday = today.weekday()
    if weekday == 6:
        return today, today
    if weekday == 5:
        return today, today + dt.timedelta(days=1)
    if weekday == 4:
        return today, today + dt.timedelta(days=2)
    friday = today + dt.timedelta(days=(4 - weekday))
    return friday, friday + dt.timedelta(days=2)


def is_weekend_highlight_skip(event: dict) -> bool:
    blob = " ".join(
        part for part in (
            event.get("act") or "",
            event.get("title") or "",
            event.get("description") or "",
        ) if part
    )
    return bool(catalog.SPOTLIGHT_FILLER_RE.search(blob))


def weekend_events(events, today=None) -> list[dict]:
    today = today or catalog.today_ct()
    start, end = venue_weekend_bounds(today)
    rows = []
    for event in events or []:
        date_s = event.get("date") or ""
        if start.isoformat() <= date_s <= end.isoformat() and not is_weekend_highlight_skip(event):
            rows.append(event)
    return sort_events(rows)


def weekend_range_label(today=None) -> str:
    today = today or catalog.today_ct()
    start, end = venue_weekend_bounds(today)
    if start == end:
        return catalog.format_pretty_date(start.isoformat())
    if start.month == end.month:
        return f"{start.strftime('%A, %B')} {start.day}–{end.day}, {end.year}"
    return f"{catalog.format_pretty_date(start.isoformat())} – {catalog.format_pretty_date(end.isoformat())}"


def price_label(event: dict) -> str:
    if catalog.is_free(event):
        return "Free"
    price = (event.get("price") or "").strip()
    return price or "Price not listed"


def time_label(event: dict) -> str:
    return (event.get("time") or "").strip() or "Time TBA"


def subvenue_label(event: dict, venue: str) -> str:
    area = (event.get("area") or "").strip()
    if not area:
        return ""
    town = display_town(venue)
    ignore = {
        town.casefold(),
        (VENUE_AREAS.get(venue) or "").casefold(),
        town_group(venue).casefold(),
        "san antonio – pearl",
        "san antonio - pearl",
        "north sa",
        "gruene / new braunfels",
    }
    if area.casefold() in ignore:
        return ""
    if area.casefold() == (venue or "").casefold():
        return ""
    return area


def _photo_file(src: str) -> pathlib.Path | None:
    raw = (src or "").strip()
    if not raw.startswith("/static/"):
        return None
    path = STATIC / raw[len("/static/"):]
    try:
        path.resolve().relative_to(STATIC.resolve())
    except ValueError:
        return None
    return path


def _clean_photo(photo: dict | None, *, venue: str) -> dict | None:
    if not isinstance(photo, dict):
        return None
    src = (photo.get("src") or "").strip()
    path = _photo_file(src)
    if path is None or not path.is_file():
        if src:
            log.warning("venue photo missing for %s: %s", venue, src)
        return None
    width = int(photo.get("width") or 0)
    height = int(photo.get("height") or 0)
    alt = (photo.get("alt") or "").strip()
    if width <= 0 or height <= 0:
        try:
            from PIL import Image
            with Image.open(path) as image:
                width, height = image.size
        except Exception:
            log.warning("venue photo dimensions missing for %s: %s", venue, src)
            return None
    payload = {
        "src": src,
        "alt": alt,
        "width": width,
        "height": height,
        "credit": (photo.get("credit") or "").strip(),
        "rights": (photo.get("rights") or "").strip(),
        "type": "image/webp" if src.lower().endswith(".webp") else "image/jpeg",
    }
    srcset = photo.get("srcset")
    if srcset:
        payload["srcset"] = srcset
    return payload


def photos_for(venue: str) -> dict:
    meta = store.VENUE_META.get(venue) or {}
    raw = meta.get("photos") or {}
    hero = _clean_photo(raw.get("hero"), venue=venue) if isinstance(raw, dict) else None
    gallery = []
    if isinstance(raw, dict):
        for item in raw.get("gallery") or []:
            cleaned = _clean_photo(item, venue=venue)
            if cleaned:
                gallery.append(cleaned)
            if len(gallery) >= 6:
                break
    return {"hero": hero, "gallery": gallery}


def content_payload(venue: str, today=None) -> dict:
    today = today or catalog.today_ct()
    place = store.venue_record(venue)
    photos = photos_for(venue)
    upcoming = upcoming_for_venue(venue, today)
    past = past_for_venue(venue, today)
    payload = {
        "venue": venue,
        "slug": slug_for(venue),
        "address": place.get("address") or "",
        "website": place.get("website") or "",
        "town": display_town(venue),
        "intro": intro_sentence(venue),
        "photos": {
            "hero": photos["hero"]["src"] if photos["hero"] else "",
            "gallery": [item["src"] for item in photos["gallery"]],
        },
        "upcoming": [
            {
                "slug": event.get("slug") or "",
                "date": event.get("date") or "",
                "time": event.get("time") or "",
                "price": event.get("price") or "",
                "act": event.get("act") or "",
                "area": event.get("area") or "",
            }
            for event in upcoming
        ],
        "past": [
            {
                "slug": event.get("slug") or "",
                "date": event.get("date") or "",
                "act": event.get("act") or "",
            }
            for event in past
        ],
    }
    if upcoming:
        payload["weekend"] = [
            event.get("slug") or ""
            for event in weekend_events(upcoming, today)
        ]
        payload["weekend_range"] = weekend_range_label(today)
    return payload


def content_hash(venue: str, today=None) -> str:
    payload = content_payload(venue, today)
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


_page_state_ready = False


def ensure_page_state_table() -> None:
    global _page_state_ready
    if _page_state_ready:
        return
    db.execute(
        """CREATE TABLE IF NOT EXISTS venue_page_state (
             slug TEXT PRIMARY KEY,
             venue TEXT NOT NULL,
             content_hash TEXT NOT NULL,
             lastmod TEXT NOT NULL
           )"""
    )
    _page_state_ready = True


def sync_page_state(today=None, *, launch: bool = False) -> bool:
    """Update per-venue lastmod when displayed content changes. Returns True if anything changed."""
    today = today or catalog.today_ct()
    ensure_page_state_table()
    persist_published_slugs()
    changed = False
    stamp = LAUNCH_DATE if launch else today.isoformat()
    for venue in FIRST_WAVE:
        slug = slug_for(venue)
        digest = content_hash(venue, today)
        row = db.query_one("SELECT * FROM venue_page_state WHERE slug = ?", (slug,))
        if row is None:
            db.execute(
                "INSERT INTO venue_page_state(slug, venue, content_hash, lastmod) VALUES (?,?,?,?)",
                (slug, venue, digest, LAUNCH_DATE),
            )
            changed = True
            continue
        if (row.get("content_hash") or "") != digest:
            db.execute(
                "UPDATE venue_page_state SET venue = ?, content_hash = ?, lastmod = ? WHERE slug = ?",
                (venue, digest, stamp if not launch else today.isoformat(), slug),
            )
            changed = True
    try:
        import pagecache
        pagecache.evict_not_found()
    except Exception:
        log.exception("venue 404 cache eviction failed")
    return changed


def page_lastmod(slug: str) -> str:
    ensure_page_state_table()
    row = db.query_one("SELECT lastmod FROM venue_page_state WHERE slug = ?", (slug,))
    if row and row.get("lastmod"):
        return row["lastmod"]
    return LAUNCH_DATE


def nearby_venues(venue: str, *, empty: bool = False, today=None) -> list[dict]:
    today = today or catalog.today_ct()
    limit = NEARBY_EMPTY_LIMIT if empty else NEARBY_LIMIT
    upcoming = store.upcoming_events(today)
    counts = {}
    next_dates = {}
    for event in upcoming:
        name = canonical_venue_name(event.get("venue") or "") or (event.get("venue") or "")
        if not is_published(name):
            continue
        counts[name] = counts.get(name, 0) + 1
        if name not in next_dates:
            next_dates[name] = event.get("date") or ""
    group = town_group(venue)
    adjacent = set(ADJACENT_GROUPS.get(group) or ())
    ranked = []
    for name in FIRST_WAVE:
        if name == venue:
            continue
        other_group = town_group(name)
        same = other_group == group
        near = other_group in adjacent or group in (ADJACENT_GROUPS.get(other_group) or ())
        has_shows = 1 if counts.get(name) else 0
        if empty and not has_shows:
            continue
        ranked.append((
            0 if same else 1 if near else 2,
            0 if has_shows else 1,
            FIRST_WAVE.index(name),
            name,
        ))
    ranked.sort()
    rows = []
    for _same, _shows, _order, name in ranked[:limit]:
        rows.append({
            "venue": name,
            "href": page_path(name),
            "town": display_town(name),
            "count": counts.get(name, 0),
            "next_date": next_dates.get(name) or "",
            "next_pretty": catalog.format_pretty_date(next_dates[name]) if next_dates.get(name) else "",
        })
    return rows


def browse_sections() -> list[dict]:
    grouped = []
    seen = []
    for venue in FIRST_WAVE:
        town = display_town(venue)
        if town not in seen:
            seen.append(town)
            grouped.append({"town": town, "venues": []})
        section = next(item for item in grouped if item["town"] == town)
        section["venues"].append({
            "venue": venue,
            "href": page_path(venue),
            "town": town,
        })
    return grouped


def town_venues(town_slug: str) -> list[dict]:
    slug = (town_slug or "").strip()
    rows = []
    gruene_first = []
    nb_rest = []
    for venue in FIRST_WAVE:
        item = {"venue": venue, "href": page_path(venue), "town": display_town(venue)}
        landing = landing_slug(venue)
        group = town_group(venue)
        if slug == "gruene" and group == "Gruene / New Braunfels":
            if landing == "gruene" or display_town(venue) == "Gruene":
                gruene_first.append(item)
            else:
                nb_rest.append(item)
            continue
        if slug == "new-braunfels" and group == "Gruene / New Braunfels":
            rows.append(item)
            continue
        if slug == "luckenbach" and venue == "Luckenbach Texas":
            rows.append(item)
            continue
        page = seo.town_page(slug) or {}
        if page.get("group") and page["group"] == group and slug not in {"gruene", "new-braunfels"}:
            rows.append(item)
            continue
        if landing == slug:
            rows.append(item)
    if slug == "gruene":
        return gruene_first + nb_rest
    return rows


def breadcrumb_items(venue: str, base_url: str) -> list[dict]:
    base = base_url.rstrip("/")
    items = [
        {"name": "Home", "href": "/", "url": base + "/"},
        {"name": "Venues", "href": "/venues", "url": base + "/venues"},
    ]
    if venue == "Luckenbach Texas":
        items.append({"name": venue, "href": "", "url": base + page_path(venue)})
        return items
    slug = landing_slug(venue)
    label = landing_label(venue)
    if slug:
        items.append({"name": label, "href": town_href(slug), "url": base + town_href(slug)})
    items.append({"name": venue, "href": "", "url": base + page_path(venue)})
    return items


def event_breadcrumb_items(event: dict, base_url: str) -> list[dict]:
    base = base_url.rstrip("/")
    venue = canonical_venue_name(event.get("venue") or "")
    town_slug = seo.landing_slug_for(event)
    town_page = seo.town_page(town_slug) or {}
    town_label = town_page.get("label") or catalog.town_for(event)
    items = [{"name": "Home", "href": "/", "url": base + "/"}]
    if venue == "Luckenbach Texas":
        items.append({"name": venue, "href": page_path(venue), "url": base + page_path(venue)})
    else:
        items.append({"name": town_label, "href": town_href(town_slug), "url": base + town_href(town_slug)})
        if venue:
            items.append({"name": venue, "href": page_path(venue), "url": base + page_path(venue)})
    items.append({
        "name": catalog.display_title(event),
        "href": "",
        "url": f"{base}/event/{event.get('slug') or ''}",
    })
    return items


def canonical_url(base_url: str, venue: str, page: int = 1) -> str:
    return base_url.rstrip("/") + page_path(venue, page=page)


def absolute_static(base_url: str, src: str) -> str:
    if not src:
        return ""
    if src.startswith("http://") or src.startswith("https://"):
        return src
    return base_url.rstrip("/") + src


def venue_jsonld_entity(venue: str, base_url: str, photos: dict | None = None) -> dict:
    photos = photos if photos is not None else photos_for(venue)
    place = store.venue_record(venue)
    canonical = canonical_url(base_url, venue)
    entity = {
        "@type": schema_type(venue),
        "@id": canonical + "#venue",
        "name": venue,
        "url": canonical,
        "address": seo.parse_postal_address(place.get("address") or "", fallback_locality=display_town(venue)),
    }
    website = catalog.safe_http_url(place.get("website") or "")
    if website:
        entity["sameAs"] = [website]
    hero = (photos or {}).get("hero")
    if hero and hero.get("src"):
        entity["image"] = absolute_static(base_url, hero["src"])
    return entity


def breadcrumb_jsonld(items: list[dict]) -> dict:
    return {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": index,
                "name": item["name"],
                "item": item["url"],
            }
            for index, item in enumerate(items, start=1)
        ],
    }


def venue_event_jsonld(event: dict, *, base_url: str, venue: str, photos: dict | None = None) -> dict:
    page = f"{base_url.rstrip('/')}/event/{event.get('slug') or ''}"
    description = event.get("description") or (
        f"{catalog.display_title(event)} at {venue} on {catalog.format_pretty_date(event.get('date') or '')}"
    )
    image = base_url.rstrip("/") + "/static/og-image.jpg"
    hero = (photos or {}).get("hero") if photos else None
    if hero and hero.get("src"):
        image = absolute_static(base_url, hero["src"])
    payload = seo.event_jsonld(
        event,
        page_url=page,
        description=description,
        image_url=image,
        place=store.venue_record(venue),
    )
    payload.pop("@context", None)
    parsed = catalog.parse_event_time(event.get("time") or "")
    if parsed is None:
        payload["startDate"] = event.get("date") or payload.get("startDate")
    end_raw = (event.get("end_time") or event.get("endTime") or "").strip()
    parsed_end = catalog.parse_event_time(end_raw) if end_raw else catalog.parse_event_end_time(event.get("time") or "")
    if parsed_end is None:
        payload.pop("endDate", None)
    location = payload.get("location") or {}
    location["@type"] = schema_type(venue)
    location["@id"] = canonical_url(base_url, venue) + "#venue"
    location["name"] = venue
    payload["location"] = location
    offers = payload.get("offers")
    if isinstance(offers, dict):
        price = seo.parse_offer_price(event.get("price") or "")
        if price is None and catalog.is_free(event):
            price = "0"
        if price is None:
            offers.pop("price", None)
            offers.pop("priceCurrency", None)
        else:
            offers["price"] = price
            offers["priceCurrency"] = "USD"
        payload["offers"] = offers
    return payload


def venue_page_jsonld(venue: str, *, base_url: str, events, breadcrumbs, photos: dict | None = None) -> dict:
    photos = photos if photos is not None else photos_for(venue)
    graph = [
        venue_jsonld_entity(venue, base_url, photos),
        breadcrumb_jsonld(breadcrumbs),
    ]
    if events:
        elements = []
        for index, event in enumerate(events, start=1):
            elements.append({
                "@type": "ListItem",
                "position": index,
                "item": venue_event_jsonld(event, base_url=base_url, venue=venue, photos=photos),
            })
        graph.append({
            "@type": "ItemList",
            "name": f"Upcoming shows at {venue}",
            "numberOfItems": len(elements),
            "itemListElement": elements,
        })
    return {"@context": "https://schema.org", "@graph": graph}


def directory_href(venue: str) -> str:
    href = venue_page_href(venue)
    if href:
        return href
    from urllib.parse import quote
    return "/?q=" + quote(venue or "")


def published_sitemap_rows() -> list[dict]:
    load_published_slugs()
    ensure_page_state_table()
    rows = []
    for venue in FIRST_WAVE:
        slug = slug_for(venue)
        rows.append({
            "venue": venue,
            "slug": slug,
            "path": f"/venues/{slug}",
            "lastmod": page_lastmod(slug),
        })
    return rows


def strip_tracking_from_url(url: str) -> str:
    parts = urlsplit(url or "")
    kept = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=False) if not k.lower().startswith("utm_")]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(kept), ""))
