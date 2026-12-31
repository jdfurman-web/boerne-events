"""In-memory per-IP token buckets for the single Render worker."""
from __future__ import annotations

import os
import socket
import sys
import threading
import time

# Browser: 60/min with a burst of 20. A normal page view is a handful of requests.
BROWSER_RATE = 60 / 60.0
BROWSER_BURST = 20

# Unknown bots and empty/script user agents: 12/min, burst 6.
BOT_RATE = 12 / 60.0
BOT_BURST = 6

# Search/AI crawlers that fail reverse-DNS or have no cheap verification: 120/min.
CRAWLER_RATE = 120 / 60.0
CRAWLER_BURST = 40

# Verified Googlebot/Bingbot (UA + reverse DNS) are exempt.
BUCKET_TTL_SECONDS = 15 * 60
DNS_CACHE_TTL_SECONDS = 60 * 60
DNS_TIMEOUT_SECONDS = 0.25

HEALTH_PATHS = {"/health", "/healthz"}
STATIC_PREFIXES = ("/static/",)
STATIC_EXACT = {"/favicon.ico", "/apple-touch-icon.png", "/og.png", "/og.jpg", "/robots.txt"}

ALLOWED_CRAWLERS = (
    "googlebot",
    "bingbot",
    "oai-searchbot",
    "chatgpt-user",
    "perplexitybot",
    "claude-searchbot",
)
SEARCH_VERIFY = {
    "googlebot": (".googlebot.com", ".google.com"),
    "bingbot": (".search.msn.com",),
}
BOT_MARKERS = (
    "bot",
    "crawl",
    "spider",
    "scrapy",
    "python-requests",
    "python-urllib",
    "curl/",
    "wget",
    "httpclient",
    "go-http-client",
    "java/",
    "libwww",
    "aiohttp",
    "httpx",
    "phantom",
    "headless",
)

_lock = threading.Lock()
_buckets: dict[str, dict] = {}
_dns_cache: dict[str, tuple[float, bool]] = {}


def rate_limit_enabled() -> bool:
    raw = (os.environ.get("HCB_RATE_LIMIT") or "").strip().lower()
    if raw in {"0", "false", "no", "off"}:
        return False
    if raw in {"1", "true", "yes", "on"}:
        return True
    if os.environ.get("PYTEST_CURRENT_TEST") or "pytest" in sys.modules:
        return False
    return True


def reset() -> None:
    with _lock:
        _buckets.clear()
        _dns_cache.clear()


def client_ip(request) -> str:
    forwarded = (request.headers.get("x-forwarded-for") or "").strip()
    if forwarded:
        return forwarded.split(",")[0].strip() or "unknown"
    real_ip = (request.headers.get("x-real-ip") or "").strip()
    if real_ip:
        return real_ip
    client = getattr(request, "client", None)
    if client and client.host:
        return client.host
    return "unknown"


def exempt_path(path: str) -> bool:
    raw = path or "/"
    if raw in HEALTH_PATHS or raw in STATIC_EXACT:
        return True
    return any(raw.startswith(prefix) for prefix in STATIC_PREFIXES)


def crawler_kind(user_agent: str) -> str | None:
    ua = (user_agent or "").lower()
    for name in ALLOWED_CRAWLERS:
        if name in ua:
            return name
    return None


def looks_like_bot(user_agent: str) -> bool:
    ua = (user_agent or "").strip().lower()
    if not ua:
        return True
    if crawler_kind(ua):
        return False
    return any(marker in ua for marker in BOT_MARKERS)


def _reverse_dns_ok(ip: str, suffixes: tuple[str, ...]) -> bool:
    now = time.monotonic()
    cached = _dns_cache.get(ip)
    if cached and cached[0] > now:
        return cached[1]
    ok = False
    previous = socket.getdefaulttimeout()
    try:
        socket.setdefaulttimeout(DNS_TIMEOUT_SECONDS)
        host, _aliases, _addrs = socket.gethostbyaddr(ip)
        host = (host or "").rstrip(".").lower()
        if any(host.endswith(suffix) for suffix in suffixes):
            forwarded = socket.gethostbyname_ex(host)
            ok = ip in (forwarded[2] or [])
    except Exception:
        ok = False
    finally:
        socket.setdefaulttimeout(previous)
    with _lock:
        _dns_cache[ip] = (now + DNS_CACHE_TTL_SECONDS, ok)
    return ok


def classify(user_agent: str, ip: str) -> str:
    """Return exempt, crawler, bot, or browser."""
    kind = crawler_kind(user_agent)
    if kind in SEARCH_VERIFY:
        if ip and ip not in {"unknown", "testclient"} and _reverse_dns_ok(ip, SEARCH_VERIFY[kind]):
            return "exempt"
        return "crawler"
    if kind:
        return "crawler"
    if looks_like_bot(user_agent):
        return "bot"
    return "browser"


def _limits(kind: str) -> tuple[float, float]:
    if kind == "bot":
        return BOT_RATE, float(BOT_BURST)
    if kind == "crawler":
        return CRAWLER_RATE, float(CRAWLER_BURST)
    return BROWSER_RATE, float(BROWSER_BURST)


def allow(ip: str, kind: str) -> tuple[bool, int]:
    """Consume one token. Returns (allowed, retry_after_seconds)."""
    if kind == "exempt":
        return True, 0
    rate, burst = _limits(kind)
    now = time.monotonic()
    key = f"{kind}:{ip}"
    with _lock:
        stale = [name for name, bucket in _buckets.items() if now - bucket["seen"] > BUCKET_TTL_SECONDS]
        for name in stale:
            _buckets.pop(name, None)
        bucket = _buckets.get(key)
        if bucket is None:
            bucket = {"tokens": burst, "seen": now}
            _buckets[key] = bucket
        elapsed = max(0.0, now - bucket["seen"])
        bucket["tokens"] = min(burst, bucket["tokens"] + elapsed * rate)
        bucket["seen"] = now
        if bucket["tokens"] >= 1.0:
            bucket["tokens"] -= 1.0
            return True, 0
        missing = 1.0 - bucket["tokens"]
        retry = max(1, int(missing / rate) + (1 if missing % rate else 0))
        return False, retry
