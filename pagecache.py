"""In-process cache of rendered public pages and feeds."""
from __future__ import annotations

import hashlib
import os
import sys
import threading
from email.utils import format_datetime, parsedate_to_datetime
from datetime import datetime, timezone

HTML_CACHE_CONTROL = "public, max-age=120, stale-while-revalidate=600"
FEED_CACHE_CONTROL = "public, max-age=180, stale-while-revalidate=600"
STATIC_CACHE_CONTROL = "public, max-age=86400, stale-while-revalidate=604800"
PRIVATE_CACHE_CONTROL = "private, no-store"

_lock = threading.Lock()
_entries: dict[str, dict] = {}
_refreshing = False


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
    with _lock:
        _entries.clear()


def cache_key(path: str, query: str) -> str:
    path = path or "/"
    query = (query or "").lstrip("?")
    return f"{path}?{query}" if query else path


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


def get(key: str) -> dict | None:
    with _lock:
        entry = _entries.get(key)
        return dict(entry) if entry else None


def put(key: str, entry: dict) -> None:
    with _lock:
        _entries[key] = dict(entry)


def stats() -> dict:
    with _lock:
        return {"entries": len(_entries), "refreshing": _refreshing}
