"""Artist directory loader and alias matching for Hill Country Beat."""
from __future__ import annotations

import json
import logging
import pathlib
import re
import unicodedata

import catalog

BASE = pathlib.Path(__file__).parent
ARTISTS_PATH = BASE / "data" / "artists.json"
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


def reset_cache() -> None:
    """Drop the in-memory artist directory. Tests use this after swapping files."""
    global _cache, _cache_key, _match_memo, _show_index, _show_index_key
    _cache = None
    _cache_key = None
    _match_memo = {}
    _show_index = None
    _show_index_key = None


def reset_match_memo() -> None:
    """Drop per-title match results and the upcoming-show index after a data refresh."""
    global _match_memo, _show_index, _show_index_key
    _match_memo = {}
    _show_index = None
    _show_index_key = None


def artists_path() -> pathlib.Path:
    return pathlib.Path(ARTISTS_PATH)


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
    return match_title(event_match_text(event or {}))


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
        if slug:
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
    for artist in all_artists():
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
