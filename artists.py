"""Artist directory loader and alias matching for Hill Country Beat."""
from __future__ import annotations

import datetime as dt
import json
import logging
import pathlib
import re
import unicodedata

import catalog

BASE = pathlib.Path(__file__).parent
ARTISTS_PATH = BASE / "data" / "artists.json"
VISIBILITY_PATH = BASE / "data" / "artist_visibility.json"
RECENT_DAYS = 90
LINK_FIELDS = ("website", "instagram", "facebook", "spotify", "x", "youtube")
UI_LINK_FIELDS = ("website", "instagram", "facebook", "spotify")
SAME_AS_FIELDS = ("instagram", "facebook", "spotify", "x", "youtube")
PERSON_KINDS = {"person", "solo", "soloist", "singer", "individual"}

QUOTE_MAP = str.maketrans({
    "\u2018": "'",
    "\u2019": "'",
    "\u201a": "'",
    "\u201b": "'",
    "\u2032": "'",
    "\u02bc": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u201e": '"',
    "\u00ab": '"',
    "\u00bb": '"',
})
DASH_RE = re.compile(r"[\u2010-\u2015\u2212\uFE58\uFE63\uFF0D\-]+")
NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
SPACE_RE = re.compile(r"\s+")

log = logging.getLogger("hillcountrybeat")

_cache: dict | None = None
_cache_key: tuple | None = None
_match_memo: dict[str, list] = {}
_show_index: dict | None = None
_show_index_key: tuple | None = None
_visibility: dict | None = None
_visibility_key: tuple | None = None
_overrides: dict | None = None
_overrides_key: tuple | None = None


def reset_cache() -> None:
    """Drop the in-memory artist directory. Tests use this after swapping files."""
    global _cache, _cache_key, _match_memo, _show_index, _show_index_key
    global _visibility, _visibility_key, _overrides, _overrides_key
    _cache = None
    _cache_key = None
    _match_memo = {}
    _show_index = None
    _show_index_key = None
    _visibility = None
    _visibility_key = None
    _overrides = None
    _overrides_key = None


def reset_match_memo() -> None:
    """Drop per-title match results and the upcoming-show index after a data refresh."""
    global _match_memo, _show_index, _show_index_key, _visibility, _visibility_key
    _match_memo = {}
    _show_index = None
    _show_index_key = None
    _visibility = None
    _visibility_key = None


def artists_path() -> pathlib.Path:
    return pathlib.Path(ARTISTS_PATH)


def visibility_path() -> pathlib.Path:
    return pathlib.Path(VISIBILITY_PATH)


def normalize(text: str) -> str:
    """Casefold and fold quotes, dashes, ampersands, accents, and punctuation."""
    raw = unicodedata.normalize("NFKD", str(text or ""))
    raw = "".join(ch for ch in raw if not unicodedata.combining(ch))
    raw = raw.translate(QUOTE_MAP)
    raw = DASH_RE.sub(" ", raw)
    raw = raw.replace("&", " and ")
    raw = raw.replace("'", "")
    raw = raw.casefold()
    raw = NON_ALNUM_RE.sub(" ", raw)
    return SPACE_RE.sub(" ", raw).strip()


def _clean_url(value) -> str:
    if value is None:
        return ""
    return catalog.safe_http_url(str(value).strip())


def _schema_type(entry: dict) -> str:
    kind = str(entry.get("type") or entry.get("kind") or "").strip().lower()
    if kind in PERSON_KINDS:
        return "Person"
    return "MusicGroup"


def _compile_alias(alias_norm: str) -> re.Pattern | None:
    if not alias_norm:
        return None
    return re.compile(r"(?<![a-z0-9])" + re.escape(alias_norm) + r"(?![a-z0-9])")


def _alias_list(entry: dict) -> list[str]:
    names = []
    seen = set()
    raw_aliases = entry.get("aliases") or []
    if isinstance(raw_aliases, str):
        raw_aliases = [raw_aliases]
    for value in [entry.get("name"), *list(raw_aliases)]:
        text = str(value or "").strip()
        key = normalize(text)
        if not text or not key or key in seen:
            continue
        seen.add(key)
        names.append(text)
    return names


def _public_artist(entry: dict) -> dict | None:
    if not isinstance(entry, dict):
        return None
    name = str(entry.get("name") or "").strip()
    slug = str(entry.get("slug") or "").strip() or catalog.slugify(name)
    if not name or not slug:
        return None
    aliases = _alias_list(entry)
    patterns = []
    for alias in aliases:
        alias_norm = normalize(alias)
        pattern = _compile_alias(alias_norm)
        if pattern is not None:
            patterns.append((alias_norm, pattern))
    if not patterns:
        return None
    links = {field: _clean_url(entry.get(field)) for field in LINK_FIELDS}
    ui_links = [
        {"kind": field, "url": links[field], "label": _link_label(field, name)}
        for field in UI_LINK_FIELDS
        if links[field]
    ]
    same_as = [links[field] for field in SAME_AS_FIELDS if links[field]]
    return {
        "name": name,
        "slug": slug,
        "aliases": aliases,
        "group": str(entry.get("group") or "").strip().upper(),
        "local": bool(entry.get("local")),
        "hometown": str(entry.get("hometown") or "").strip(),
        "schema_type": _schema_type(entry),
        "website": links["website"],
        "instagram": links["instagram"],
        "facebook": links["facebook"],
        "spotify": links["spotify"],
        "x": links["x"],
        "youtube": links["youtube"],
        "ui_links": ui_links,
        "same_as": same_as,
        "patterns": patterns,
        "href": f"/artists/{slug}",
    }


def _link_label(kind: str, name: str) -> str:
    labels = {
        "website": f"{name} website",
        "instagram": f"{name} on Instagram",
        "facebook": f"{name} on Facebook",
        "spotify": f"{name} on Spotify",
    }
    return labels.get(kind, f"{name} {kind}")


def _read_entries(path: pathlib.Path) -> list:
    try:
        if not path.is_file():
            return []
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return []
        payload = json.loads(raw)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        log.warning("artist directory could not be loaded: %s", type(exc).__name__)
        return []
    if isinstance(payload, dict):
        payload = payload.get("artists") or payload.get("items") or []
    if not isinstance(payload, list):
        return []
    return payload


def _load_directory(path: pathlib.Path) -> dict:
    artists = []
    by_slug = {}
    for entry in _read_entries(path):
        artist = _public_artist(entry)
        if not artist or artist["slug"] in by_slug:
            continue
        artists.append(artist)
        by_slug[artist["slug"]] = artist
    for artist in artists:
        for alias in artist.get("aliases") or []:
            alias_slug = catalog.slugify(alias)
            if alias_slug and alias_slug not in by_slug:
                by_slug[alias_slug] = artist
    return {"artists": artists, "by_slug": by_slug}


def directory() -> dict:
    """Load data/artists.json once and reuse the compiled matchers."""
    global _cache, _cache_key
    path = artists_path()
    try:
        stat = path.stat()
        key = (str(path), stat.st_mtime_ns, stat.st_size)
    except OSError:
        key = (str(path), None, None)
    if _cache is not None and _cache_key == key:
        return _cache
    _cache = _load_directory(path)
    _cache_key = key
    return _cache


def all_artists() -> list[dict]:
    return list(directory()["artists"])


def artist_by_slug(slug: str) -> dict | None:
    return directory()["by_slug"].get((slug or "").strip())


def event_match_text(event: dict) -> str:
    parts = []
    for key in ("act", "title"):
        value = str((event or {}).get(key) or "").strip()
        if value and value not in parts:
            parts.append(value)
    return " ".join(parts)


HONORED_AFTER_RE = re.compile(
    r"\b(?:celebrating the music of|tribute to|salute to|songs of|music of)\b"
)
TRIBUTE_WORD_RE = re.compile(r"\btribute\b")


def honored_spans(title: str) -> list[tuple[int, int]]:
    """Spans of a normalized title that name the honored artist, not the performer."""
    haystack = normalize(title)
    spans = []
    for match in HONORED_AFTER_RE.finditer(haystack):
        spans.append((match.end(), len(haystack)))
    for match in TRIBUTE_WORD_RE.finditer(haystack):
        rest = haystack[match.end():].lstrip()
        if rest == "to" or rest.startswith("to "):
            continue
        spans.append((0, match.start()))
    return spans


def _position_is_honored(pos: int, spans: list[tuple[int, int]]) -> bool:
    return any(start <= pos < end for start, end in spans)


def match_title(title: str) -> list[dict]:
    """Return directory artists named in a title, in title order, deduped."""
    memo_key = str(title or "")
    cached = _match_memo.get(memo_key)
    if cached is not None:
        return list(cached)
    haystack = normalize(title)
    if not haystack:
        _match_memo[memo_key] = []
        return []
    honored = honored_spans(title)
    hits = []
    for index, artist in enumerate(all_artists()):
        matched = False
        alias_pos = None
        name_norm = normalize(artist["name"])
        name_pos = None
        for alias_norm, pattern in artist["patterns"]:
            if haystack == alias_norm:
                pos = 0
                found = True
            else:
                hit = pattern.search(haystack)
                found = hit is not None
                pos = hit.start() if hit else None
            if not found:
                continue
            matched = True
            alias_pos = pos if alias_pos is None else min(alias_pos, pos)
            if alias_norm == name_norm:
                name_pos = pos if name_pos is None else min(name_pos, pos)
        if not matched:
            continue
        if name_pos is None:
            name_hit = _compile_alias(name_norm)
            found_name = name_hit.search(haystack) if name_hit else None
            if found_name:
                name_pos = found_name.start()
        order = name_pos if name_pos is not None else (alias_pos if alias_pos is not None else 0)
        if _position_is_honored(order, honored):
            continue
        hits.append((order, index, artist))
    hits.sort(key=lambda item: (item[0], item[1]))
    matched = []
    seen = set()
    for _pos, _index, artist in hits:
        if artist["slug"] in seen:
            continue
        seen.add(artist["slug"])
        matched.append(artist)
    _match_memo[memo_key] = matched
    return list(matched)


def match_event(event: dict) -> list[dict]:
    return [annotate_artist(artist) for artist in match_title(event_match_text(event or {}))]


def _show_sort_key(event: dict):
    return (event.get("date") or "9999-99-99", event.get("time") or "", event.get("slug") or "")


def index_shows(events) -> dict:
    """Match each event once and group upcoming shows by artist slug."""
    by_artist = {artist["slug"]: [] for artist in all_artists()}
    for event in events or []:
        for artist in match_event(event):
            by_artist.setdefault(artist["slug"], []).append(event)
    for shows in by_artist.values():
        shows.sort(key=_show_sort_key)
    return by_artist


def rebuild_show_index(events) -> dict:
    """Precompute artist → shows after a refresh or boot."""
    global _show_index, _show_index_key
    upcoming = list(events or [])
    key = tuple((event.get("slug") or "", event.get("date") or "", event.get("act") or "") for event in upcoming)
    _show_index = index_shows(upcoming)
    _show_index_key = key
    return _show_index


def shows_by_artist(events) -> dict:
    upcoming = list(events or [])
    key = tuple((event.get("slug") or "", event.get("date") or "", event.get("act") or "") for event in upcoming)
    if _show_index is not None and _show_index_key == key:
        return _show_index
    return rebuild_show_index(upcoming)


def events_for_artist(events, slug: str) -> list[dict]:
    wanted = (slug or "").strip()
    if not wanted:
        return []
    indexed = shows_by_artist(events).get(wanted)
    if indexed is not None:
        return list(indexed)
    return [event for event in events or [] if any(artist["slug"] == wanted for artist in match_event(event))]


def performer_jsonld(matched, *, base_url: str = "") -> dict | list | None:
    items = []
    base = (base_url or "").rstrip("/")
    for artist in matched or []:
        item = {
            "@type": artist.get("schema_type") or "MusicGroup",
            "name": artist.get("name") or "",
        }
        slug = str(artist.get("slug") or "").strip()
        visible = artist.get("visible")
        if visible is None:
            visible = artist_is_visible(slug) if slug else True
        if slug and visible:
            path = f"/artists/{slug}"
            item["url"] = f"{base}{path}" if base else path
            same_as = []
            website = (artist.get("website") or "").strip()
            if website:
                same_as.append(website)
            for url in artist.get("same_as") or []:
                if url and url not in same_as:
                    same_as.append(url)
            if same_as:
                item["sameAs"] = same_as
        items.append(item)
    if not items:
        return None
    if len(items) == 1:
        return items[0]
    return items


def sort_name(name: str) -> str:
    return catalog.venue_sort_name(name)


def directory_sections(events) -> dict:
    """Locals (group B) first, then headliners A–Z, with live show counts."""
    upcoming = list(events or [])
    indexed = shows_by_artist(upcoming)
    rows = []
    for artist in visible_artists():
        shows = list(indexed.get(artist["slug"]) or [])
        next_show = None
        if shows:
            first = shows[0]
            next_show = {
                "title": catalog.display_title(first),
                "date": first.get("date") or "",
                "pretty_date": catalog.format_pretty_date(first.get("date") or ""),
                "href": f"/event/{first['slug']}" if first.get("slug") else "/",
                "venue": first.get("venue") or "",
            }
        rows.append({
            **{key: artist[key] for key in (
                "name", "slug", "group", "local", "hometown", "website",
                "instagram", "facebook", "spotify", "ui_links", "href",
                "schema_type", "same_as",
            )},
            "show_count": len(shows),
            "next_show": next_show,
        })
    locals_ = [row for row in rows if row["group"] == "B"]
    headliners = [row for row in rows if row["group"] != "B"]
    locals_.sort(key=lambda row: sort_name(row["name"]))
    headliners.sort(key=lambda row: sort_name(row["name"]))
    return {"locals": locals_, "headliners": headliners, "artists": locals_ + headliners}


def _file_key(path: pathlib.Path) -> tuple:
    try:
        stat = path.stat()
        return (str(path), stat.st_mtime_ns, stat.st_size)
    except OSError:
        return (str(path), None, None)


def _override_tokens(payload, key: str) -> set[str]:
    raw = []
    if isinstance(payload, dict):
        raw = payload.get(key) or []
    if isinstance(raw, str):
        raw = [raw]
    tokens = set()
    for value in raw or []:
        text = str(value or "").strip()
        if text:
            tokens.add(text)
            tokens.add(catalog.slugify(text))
            tokens.add(normalize(text))
    return tokens


def load_visibility_overrides() -> dict:
    """Read optional force_hide / force_show lists. Missing file means no overrides."""
    global _overrides, _overrides_key
    path = visibility_path()
    key = _file_key(path)
    if _overrides is not None and _overrides_key == key:
        return _overrides
    payload = {}
    try:
        if path.is_file():
            raw = path.read_text(encoding="utf-8").strip()
            if raw:
                loaded = json.loads(raw)
                if isinstance(loaded, dict):
                    payload = loaded
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        log.warning("artist visibility overrides could not be loaded: %s", type(exc).__name__)
        payload = {}
    _overrides = {
        "force_hide": _override_tokens(payload, "force_hide"),
        "force_show": _override_tokens(payload, "force_show"),
    }
    _overrides_key = key
    return _overrides


def _artist_override_keys(artist: dict) -> set[str]:
    keys = {
        str(artist.get("slug") or "").strip(),
        catalog.slugify(artist.get("name") or ""),
        normalize(artist.get("name") or ""),
    }
    for alias in artist.get("aliases") or []:
        keys.add(catalog.slugify(alias))
        keys.add(normalize(alias))
        keys.add(str(alias).strip())
    return {key for key in keys if key}


def _override_hit(artist: dict, tokens: set[str]) -> bool:
    return bool(tokens and (_artist_override_keys(artist) & tokens))


def covered_venue(event: dict) -> bool:
    """True when the event is at a venue this calendar covers."""
    venue = str((event or {}).get("venue") or "").strip()
    if not venue:
        return False
    try:
        import store
        if venue in store.VENUE_META:
            return True
    except Exception:
        pass
    town = catalog.town_for(event or {})
    covered_towns = {label for _slug, label in catalog.TOWNS}
    covered_towns.update(catalog.TOWN_SLUGS.values())
    return town in covered_towns


def _event_day(event: dict) -> dt.date | None:
    raw = str((event or {}).get("date") or "").strip()
    try:
        return dt.date.fromisoformat(raw[:10])
    except ValueError:
        return None


def _visibility_events(events=None, today=None):
    if events is not None:
        return list(events)
    try:
        import store
        return store.events_in_artist_window(today)
    except Exception:
        log.exception("artist visibility events could not be loaded")
        return None


def _event_index_key(events) -> tuple:
    return tuple(
        (
            event.get("slug") or "",
            event.get("date") or "",
            event.get("act") or "",
            event.get("venue") or "",
            event.get("status") or "",
        )
        for event in events or []
    )


def _visibility_generation(today=None):
    """Cheap fingerprint so request paths do not reload the full event window."""
    today = today or catalog.today_ct()
    start = (today - dt.timedelta(days=RECENT_DAYS)).isoformat()
    try:
        import db
        row = db.query_one(
            """SELECT COUNT(*) AS n,
                      COALESCE(MAX(id), 0) AS max_id,
                      COALESCE(SUM(
                        LENGTH(COALESCE(act, '')) +
                        LENGTH(COALESCE(date, '')) +
                        LENGTH(COALESCE(status, '')) +
                        LENGTH(COALESCE(venue, ''))
                      ), 0) AS sig
               FROM events
               WHERE status IN ('live', 'ended') AND date >= ?""",
            (start,),
        )
    except Exception:
        return None
    if not row:
        return None
    return (
        today.isoformat(),
        int(row["n"] or 0),
        int(row["max_id"] or 0),
        int(row["sig"] or 0),
        _file_key(visibility_path()),
        _file_key(artists_path()),
    )


def rebuild_visibility(events=None, today=None) -> dict:
    """Recompute ACTIVE/HIDDEN from current event data and optional overrides."""
    global _visibility, _visibility_key
    today = today or catalog.today_ct()
    window = _visibility_events(events, today)
    if window is None:
        visible = {artist["slug"]: True for artist in all_artists()}
        _visibility = visible
        _visibility_key = None
        return _visibility
    overrides = load_visibility_overrides()
    active = {artist["slug"]: False for artist in all_artists()}
    horizon = today - dt.timedelta(days=RECENT_DAYS)
    for event in window:
        day = _event_day(event)
        if day is None or day < horizon or not covered_venue(event):
            continue
        for artist in match_title(event_match_text(event)):
            active[artist["slug"]] = True
    visible = {}
    for artist in all_artists():
        slug = artist["slug"]
        if _override_hit(artist, overrides["force_show"]):
            visible[slug] = True
        elif _override_hit(artist, overrides["force_hide"]):
            visible[slug] = False
        else:
            visible[slug] = bool(active.get(slug))
    _visibility = visible
    if events is None:
        _visibility_key = _visibility_generation(today)
    else:
        _visibility_key = (
            today.isoformat(),
            _event_index_key(window),
            _file_key(visibility_path()),
            _file_key(artists_path()),
        )
    return _visibility


def visibility_map(events=None, today=None) -> dict:
    today = today or catalog.today_ct()
    if events is not None:
        return rebuild_visibility(events, today=today)
    key = _visibility_generation(today)
    if key is None:
        return rebuild_visibility(None, today=today)
    if _visibility is not None and _visibility_key == key:
        return _visibility
    return rebuild_visibility(None, today=today)


def artist_is_visible(slug: str, events=None, today=None) -> bool:
    artist = artist_by_slug(slug)
    if not artist:
        return False
    try:
        mapping = visibility_map(events, today=today)
    except Exception:
        log.exception("artist visibility lookup failed")
        return True
    return bool(mapping.get(artist["slug"]))


def visible_artists(events=None, today=None) -> list[dict]:
    mapping = visibility_map(events, today=today)
    return [artist for artist in all_artists() if mapping.get(artist["slug"])]


def hidden_artists(events=None, today=None) -> list[dict]:
    mapping = visibility_map(events, today=today)
    return [artist for artist in all_artists() if not mapping.get(artist["slug"])]


def annotate_artist(artist: dict) -> dict:
    row = dict(artist or {})
    slug = str(row.get("slug") or "").strip()
    visible = artist_is_visible(slug) if slug else False
    row["visible"] = visible
    row["href"] = f"/artists/{row['slug']}" if visible and row.get("slug") else ""
    return row


def event_allows_artist_promotion(event: dict) -> bool:
    """Skip featured/spotlight rows whose directory artists are all hidden."""
    matched = match_title(event_match_text(event or {}))
    if not matched:
        return True
    return any(artist_is_visible(artist["slug"]) for artist in matched)
