"""In-process cache of rendered public pages and feeds."""
from __future__ import annotations

import hashlib
import logging
import os
import sys
import threading
from collections import OrderedDict
from datetime import datetime, timezone
from email.utils import format_datetime, parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode

HTML_CACHE_CONTROL = "public, max-age=120, stale-while-revalidate=600"
REDIRECT_CACHE_CONTROL = "public, max-age=60, stale-while-revalidate=300"
FEED_CACHE_CONTROL = "public, max-age=180, stale-while-revalidate=600"
STATIC_CACHE_CONTROL = "public, max-age=86400, stale-while-revalidate=604800"
PRIVATE_CACHE_CONTROL = "private, no-store"

MAX_ENTRIES = 300
MAX_BYTES = 50 * 1024 * 1024
# Query params that change rendered listing HTML. Unknown params are ignored.
LISTING_QUERY_PARAMS = ("page", "q", "town", "when")
log = logging.getLogger("hillcountrybeat")

_lock = threading.Lock()
_entries: OrderedDict[str, dict] = OrderedDict()
_bytes = 0
_refreshing = False
_chicago_date = ""


def chicago_today() -> str:
    try:
        import catalog
        return catalog.today_ct().isoformat()
    except Exception:
        return datetime.now(timezone.utc).date().isoformat()


def expire_if_chicago_date_changed() -> None:
    """Drop cached HTML when the America/Chicago calendar date rolls over."""
    global _chicago_date
    today = chicago_today()
    with _lock:
        previous = _chicago_date
        _chicago_date = today
    if previous and previous != today:
        invalidate()
        try:
            import venues
            venues.sync_page_state()
        except Exception:
            log.exception("venue page state sync failed after Chicago date rollover")


def cache_enabled() -> bool:
    raw = (os.environ.get("HCB_PAGE_CACHE") or "").strip().lower()
    if raw in {"0", "false", "no", "off"}:
        return False
    if raw in {"1", "true", "yes", "on"}:
        return True
    if os.environ.get("PYTEST_CURRENT_TEST") or "pytest" in sys.modules:
        return False
    return True


def set_refreshing(value: bool) -> None:
    global _refreshing
    _refreshing = bool(value)


def is_refreshing() -> bool:
    return _refreshing


def invalidate() -> None:
    global _bytes
    with _lock:
        _entries.clear()
        _bytes = 0


def evict_not_found() -> int:
    """Drop cached 404s so a newly valid venue or alias is not stuck behind a miss."""
    global _bytes
    removed = 0
    with _lock:
        stale = [key for key, entry in _entries.items() if int(entry.get("status") or 0) == 404]
        for key in stale:
            old = _entries.pop(key, None)
            if old is not None:
                _bytes = max(0, _bytes - int(old.get("size") or 0))
                removed += 1
    return removed


def allowed_query_params(path: str) -> tuple[str, ...]:
    raw = path or "/"
    if raw == "/" or raw.startswith("/upcoming/page/"):
        return LISTING_QUERY_PARAMS
    slug = raw.strip("/")
    try:
        import seo
        if slug in seo.LANDING_SLUGS:
            return ("page", "q", "when")
    except Exception:
        pass
    if raw.startswith("/venues/") or raw.startswith("/venue/"):
        return ("page",)
    return ()


def normalize_query(path: str, query: str) -> str:
    allowed = set(allowed_query_params(path))
    if not allowed:
        return ""
    kept = []
    for key, value in parse_qsl((query or "").lstrip("?"), keep_blank_values=False):
        if key in allowed and value:
            kept.append((key, value))
    kept.sort(key=lambda item: (item[0], item[1]))
    return urlencode(kept)


def cache_key(path: str, query: str) -> str:
    path = path or "/"
    normalized = normalize_query(path, query)
    return f"{path}?{normalized}" if normalized else path


def full_query_cache_key(path: str, query: str) -> str:
    """Cache key that keeps the full query string, used for redirects and 404s."""
    path = path or "/"
    kept = []
    for key, value in parse_qsl((query or "").lstrip("?"), keep_blank_values=False):
        if value:
            kept.append((key, value))
    kept.sort(key=lambda item: (item[0], item[1]))
    normalized = urlencode(kept)
    return f"{path}?{normalized}" if normalized else path


def skip_path(path: str) -> bool:
    raw = path or "/"
    if raw in {"/health", "/healthz"}:
        return True
    if raw.startswith("/internal") or raw.startswith("/admin"):
        return True
    return False


def is_feed_path(path: str) -> bool:
    raw = path or ""
    return raw in {"/events.json", "/sitemap.xml", "/robots.txt", "/llms.txt"} or raw.endswith(".ics")


def is_static_path(path: str) -> bool:
    raw = path or ""
    return raw.startswith("/static/") or raw in {
        "/favicon.ico",
        "/apple-touch-icon.png",
        "/og.png",
        "/og.jpg",
    }


def cache_control_for(path: str) -> str:
    if skip_path(path) or (path or "").startswith("/admin"):
        return PRIVATE_CACHE_CONTROL
    if is_static_path(path):
        return STATIC_CACHE_CONTROL
    if is_feed_path(path):
        return FEED_CACHE_CONTROL
    return HTML_CACHE_CONTROL


def cache_control_for_status(path: str, status: int) -> str:
    if status in {301, 302, 307, 308, 404}:
        return REDIRECT_CACHE_CONTROL
    return cache_control_for(path)


def make_etag(body: bytes) -> str:
    digest = hashlib.sha256(body or b"").hexdigest()[:20]
    return f'"{digest}"'


def http_date(stamp: datetime | None = None) -> str:
    when = stamp or datetime.now(timezone.utc)
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return format_datetime(when.astimezone(timezone.utc), usegmt=True)


def parse_http_date(value: str | None) -> datetime | None:
    raw = (value or "").strip()
    if not raw:
        return None
    try:
        stamp = parsedate_to_datetime(raw)
    except (TypeError, ValueError, IndexError):
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp


def etag_matches(header: str | None, etag: str) -> bool:
    raw = (header or "").strip()
    if not raw or not etag:
        return False
    if raw == "*":
        return True
    wanted = etag.strip()
    for part in raw.split(","):
        candidate = part.strip()
        if candidate.startswith("W/"):
            candidate = candidate[2:].strip()
        if candidate == wanted:
            return True
    return False


def not_modified(request_headers, *, etag: str, last_modified: str) -> bool:
    inm = request_headers.get("if-none-match")
    if inm:
        return etag_matches(inm, etag)
    ims = parse_http_date(request_headers.get("if-modified-since"))
    current = parse_http_date(last_modified)
    if ims is None or current is None:
        return False
    return ims >= current.replace(microsecond=0)


def _entry_size(entry: dict) -> int:
    body = entry.get("body") or b""
    headers = entry.get("headers") or {}
    extra = sum(len(str(k)) + len(str(v)) for k, v in headers.items())
    return len(body) + extra


def _evict_if_needed() -> None:
    global _bytes
    while _entries and (len(_entries) > MAX_ENTRIES or _bytes > MAX_BYTES):
        _key, old = _entries.popitem(last=False)
        _bytes = max(0, _bytes - int(old.get("size") or 0))


def get(key: str) -> dict | None:
    expire_if_chicago_date_changed()
    with _lock:
        entry = _entries.get(key)
        if entry is None:
            return None
        _entries.move_to_end(key)
        return dict(entry)


def put(key: str, entry: dict) -> None:
    global _bytes
    stored = dict(entry)
    stored["size"] = _entry_size(stored)
    with _lock:
        previous = _entries.pop(key, None)
        if previous is not None:
            _bytes = max(0, _bytes - int(previous.get("size") or 0))
        if stored["size"] > MAX_BYTES:
            return
        _entries[key] = stored
        _bytes += stored["size"]
        _evict_if_needed()


def stats() -> dict:
    with _lock:
        return {
            "entries": len(_entries),
            "bytes": _bytes,
            "refreshing": _refreshing,
        }
