"""Hill Country Beat v2 — FastAPI app."""
from __future__ import annotations

import datetime as dt
import hmac
import json
import logging
import os
import pathlib
import sys
import threading
from contextlib import asynccontextmanager
from urllib.parse import quote, urlencode

import requests
from fastapi import BackgroundTasks, FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

import artists
import assets
import catalog
import db
import pagecache
import ratelimit
import scraper
import seo
import store
import venues

BASE = pathlib.Path(__file__).parent
SITE_NAME = "Hill Country Beat"
SITE_TAGLINE = "Your Texas Hill Country live music and events guide, in one place."
SITE_DOMAIN = "hillcountrybeat.com"
CONTACT_EMAIL = "info@hillcountrybeat.com"
SOCIAL = {
    "x": "https://x.com/HillCountryBeat",
    "instagram": "https://www.instagram.com/hillcountrybeat",
    "facebook": "https://www.facebook.com/HillCountryBeat",
}
ORG_JSONLD = {
    "@context": "https://schema.org",
    "@type": "Organization",
    "name": "Hill Country Beat",
    "url": "https://hillcountrybeat.com",
    "logo": "https://hillcountrybeat.com/static/icon-512.png",
    "email": "info@hillcountrybeat.com",
    "sameAs": [
        SOCIAL["x"],
        SOCIAL["facebook"],
        SOCIAL["instagram"],
    ],
}


def cf_beacon_token() -> str:
    return (os.environ.get("CF_BEACON_TOKEN") or "").strip()


templates = Jinja2Templates(directory=str(BASE / "templates"))
templates.env.filters["urlencode"] = lambda value: quote(str(value or ""), safe="")
templates.env.globals["display_title"] = catalog.display_title
templates.env.globals["city_for"] = catalog.city_for
templates.env.globals["town_for"] = catalog.town_for
templates.env.globals["is_free"] = catalog.is_free
templates.env.globals["date_block"] = catalog.date_block
templates.env.globals["artists_for"] = artists.match_event
templates.env.globals["venue_page_href"] = venues.venue_page_href
templates.env.globals["venue_price_label"] = venues.price_label
templates.env.globals["venue_subvenue"] = venues.subvenue_label
templates.env.globals["town_href"] = venues.town_href
templates.env.globals["cf_beacon_token"] = cf_beacon_token()
_refresh_lock = threading.Lock()
_scheduler = None
log = logging.getLogger("hillcountrybeat")
if not log.handlers:
    _log_handler = logging.StreamHandler()
    _log_handler.setFormatter(logging.Formatter("%(levelname)s:%(name)s:%(message)s"))
    log.addHandler(_log_handler)
    log.setLevel(logging.INFO)
SCHEDULER_TZ = "America/Chicago"
SCHEDULER_HOUR = 6
SCHEDULER_MINUTE = 0
STARTUP_REFRESH_DELAY_SECONDS = 20
STARTUP_REFRESH_MIN_AGE_MIN_DEFAULT = 60
BEEHIIV_TIMEOUT_SECONDS = 5
BEEHIIV_UTM_SOURCE = "hillcountrybeat.com"
PAGE_SIZE = 60
WORKER_THREADS = 4
MAX_INFLIGHT = 24
_inflight = 0
_inflight_lock = threading.Lock()


def admin_token() -> str:
    return (os.environ.get("ADMIN_TOKEN") or "").strip()


def beehiiv_credentials() -> tuple[str, str]:
    api_key = (os.environ.get("BEEHIIV_API_KEY") or "").strip()
    publication_id = (os.environ.get("BEEHIIV_PUBLICATION_ID") or "").strip()
    return api_key, publication_id


def sync_subscriber_to_beehiiv(email: str) -> None:
    """Push a validated signup to beehiiv. Never raises; never logs the API key."""
    api_key, publication_id = beehiiv_credentials()
    if not api_key or not publication_id:
        return
    url = f"https://api.beehiiv.com/v2/publications/{publication_id}/subscriptions"
    try:
        response = requests.post(
            url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "email": email,
                "reactivate_existing": True,
                "send_welcome_email": True,
                "utm_source": BEEHIIV_UTM_SOURCE,
            },
            timeout=BEEHIIV_TIMEOUT_SECONDS,
        )
    except Exception as exc:
        log.warning("beehiiv subscription sync failed: %s", type(exc).__name__)
        return
    if not (200 <= response.status_code < 300):
        log.warning("beehiiv subscription sync returned HTTP %s", response.status_code)


def public_base(request: Request) -> str:
    configured = (os.environ.get("SITE_URL") or "").strip().rstrip("/")
    if configured:
        return configured
    fallback = str(request.base_url).rstrip("/")
    return fallback or "https://hillcountrybeat.com"


def json_for_script(data) -> str:
    """Serialize JSON for an HTML script tag without allowing a breakout."""
    return (
        json.dumps(data, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def admin_ok(request: Request, token: str = "") -> bool:
    expected = admin_token()
    if not expected:
        return False
    candidates = [
        token,
        request.query_params.get("token") or "",
        request.headers.get("x-admin-token") or "",
        request.cookies.get("hcb_admin") or "",
    ]
    return any(c and hmac.compare_digest(c, expected) for c in candidates)


def ctx(request: Request, **extra):
    today = catalog.today_ct()
    upcoming = store.upcoming_events(today)
    data = {
        "request": request,
        "site_name": SITE_NAME,
        "site_domain": SITE_DOMAIN,
        "contact_email": CONTACT_EMAIL,
        "social": SOCIAL,
        "org_jsonld": json_for_script(ORG_JSONLD),
        "today": today.isoformat(),
        "issue_date": catalog.format_issue_date(today),
        "upcoming_count": len(upcoming),
        "towns": catalog.TOWNS,
        "landing_towns": seo.LANDING_TOWNS,
        "chips": catalog.WHEN_CHIPS,
        "town_chip_active": seo.town_chip_active,
        "base_url": public_base(request),
        "og_image": public_base(request) + "/static/og-image.jpg",
        "og_image_alt": "Hill Country Beat — live music, markets, and Hill Country events",
        "og_image_type": "image/jpeg",
        "og_image_width": 1200,
        "og_image_height": 630,
        "year": today.year,
        "flash": request.query_params.get("flash") or extra.pop("flash", ""),
        "flash_kind": "err" if (request.query_params.get("kind") or extra.pop("flash_kind", "ok")) == "err" else "ok",
        "page": 1,
        "pages": 1,
        "pager_prev": "",
        "pager_next": "",
        "rel_prev": "",
        "rel_next": "",
    }
    data.update(extra)
    return data


def render(request: Request, name: str, status_code=200, **extra):
    return templates.TemplateResponse(request, name, ctx(request, **extra), status_code=status_code)


def query_without(request: Request, *drop):
    params = [(k, v) for k, v in request.query_params.multi_items() if k not in drop and v]
    return urlencode(params)


def grouped_listing(events):
    grouped = []
    current = None
    bucket = []
    for event in events:
        if event["date"] != current:
            if bucket:
                grouped.append((current, bucket))
            current = event["date"]
            bucket = [event]
        else:
            bucket.append(event)
    if bucket:
        grouped.append((current, bucket))
    pretty_dates = {d: catalog.format_pretty_date(d) for d, _ in grouped}
    day_rules = {d: catalog.format_day_rule(d) for d, _ in grouped}
    date_blocks = {e["date"]: catalog.date_block(e["date"]) for e in events}
    return grouped, pretty_dates, day_rules, date_blocks


def parse_page(value) -> int:
    try:
        page = int(value)
    except (TypeError, ValueError):
        return 1
    return page if page >= 1 else 1


def paginate_events(events, page: int, size: int = PAGE_SIZE):
    rows = list(events or [])
    total = len(rows)
    pages = max(1, (total + size - 1) // size) if total else 1
    page = min(max(1, page), pages)
    start = (page - 1) * size
    return rows[start:start + size], page, pages, total


def listing_query(*, when="", town="", q="", page=1, include_town=True) -> str:
    params = []
    if when:
        params.append(("when", when))
    if include_town and town:
        params.append(("town", town))
    if q:
        params.append(("q", q))
    if page and page > 1:
        params.append(("page", str(page)))
    return urlencode(params)


def listing_href(path: str, *, when="", town="", q="", page=1, unfiltered_home=False) -> str:
    if unfiltered_home and not when and not town and not q:
        if page <= 1:
            return "/"
        return f"/upcoming/page/{page}"
    query = listing_query(when=when, town=town, q=q, page=page, include_town=not path.strip("/"))
    if path != "/" and town and not when and not q and page <= 1:
        return path
    return path + (("?" + query) if query else "")


def listing_payload(upcoming, *, when="", town="", q="", today=None, page=1):
    today = today or catalog.today_ct()
    filtered = catalog.filter_events(upcoming, when=when, town=town, q=q, today=today)
    page_events, page, pages, total = paginate_events(filtered, parse_page(page))
    grouped, pretty_dates, day_rules, date_blocks = grouped_listing(page_events)
    return {
        "events": page_events,
        "grouped": grouped,
        "pretty_dates": pretty_dates,
        "day_rules": day_rules,
        "date_blocks": date_blocks,
        "filtered_count": total,
        "when": when,
        "town": town,
        "q": q,
        "page": page,
        "pages": pages,
        "page_size": PAGE_SIZE,
        "has_more": page < pages,
        "filters_active": bool(when or town or q),
    }


def pager_links(path: str, listing: dict, *, unfiltered_home=False) -> dict:
    page = listing.get("page") or 1
    pages = listing.get("pages") or 1
    kwargs = {
        "when": listing.get("when") or "",
        "town": listing.get("town") or "",
        "q": listing.get("q") or "",
        "unfiltered_home": unfiltered_home,
    }
    return {
        "pager_prev": listing_href(path, page=page - 1, **kwargs) if page > 1 else "",
        "pager_next": listing_href(path, page=page + 1, **kwargs) if page < pages else "",
        "rel_prev": listing_href(path, page=page - 1, **kwargs) if page > 1 else "",
        "rel_next": listing_href(path, page=page + 1, **kwargs) if page < pages else "",
    }


def _truthy_env(name: str) -> bool:
    return (os.environ.get(name) or "").strip().lower() in {"1", "true", "yes", "on"}


def scheduler_enabled() -> bool:
    """Daily scrape loop stays off in pytest and when DISABLE_SCHEDULER=1."""
    if _truthy_env("DISABLE_SCHEDULER") or _truthy_env("HCB_DISABLE_SCHEDULER"):
        return False
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return False
    if "pytest" in sys.modules:
        return False
    return True


def parse_last_refresh(value: str | None) -> dt.datetime | None:
    raw = (value or "").strip()
    if not raw:
        return None
    try:
        stamp = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=catalog.CT)
    return stamp


def startup_refresh_min_age_minutes() -> int:
    raw = (os.environ.get("STARTUP_REFRESH_MIN_AGE_MIN") or "").strip()
    if not raw:
        return STARTUP_REFRESH_MIN_AGE_MIN_DEFAULT
    try:
        value = int(raw)
    except ValueError:
        return STARTUP_REFRESH_MIN_AGE_MIN_DEFAULT
    return value if value >= 0 else STARTUP_REFRESH_MIN_AGE_MIN_DEFAULT


def startup_refresh_decision(
    last_refresh: str | None,
    *,
    now: dt.datetime,
    min_age_minutes: int = STARTUP_REFRESH_MIN_AGE_MIN_DEFAULT,
    scheduler_on: bool = True,
    startup_disabled: bool = False,
) -> tuple[bool, str]:
    """Pure decision: whether a boot-time scrape should run, and why."""
    if not scheduler_on:
        return False, "scheduler disabled"
    if startup_disabled:
        return False, "DISABLE_STARTUP_REFRESH is set"
    stamp = parse_last_refresh(last_refresh)
    if stamp is None:
        if (last_refresh or "").strip():
            return True, "last_refresh is unreadable"
        return True, "last_refresh is missing"
    if now.tzinfo is None:
        now = now.replace(tzinfo=catalog.CT)
    age_minutes = (now - stamp).total_seconds() / 60.0
    if age_minutes < min_age_minutes:
        return False, (
            f"last_refresh is {age_minutes:.0f} minutes old "
            f"(threshold {min_age_minutes})"
        )
    return True, (
        f"last_refresh is {age_minutes:.0f} minutes old "
        f"(threshold {min_age_minutes})"
    )


def start_scheduler():
    global _scheduler
    if not scheduler_enabled():
        return None
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
        from apscheduler.triggers.cron import CronTrigger
    except Exception:
        log.exception("APScheduler is unavailable; daily refresh is disabled")
        return None
    _scheduler = BackgroundScheduler(timezone=SCHEDULER_TZ)
    _scheduler.add_job(
        run_refresh,
        CronTrigger(hour=SCHEDULER_HOUR, minute=SCHEDULER_MINUTE, timezone=SCHEDULER_TZ),
        id="daily-scrape",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    _scheduler.start()
    return _scheduler


def schedule_startup_refresh():
    """Queue a one-shot scrape shortly after boot. Never blocks startup or /health."""
    should_run, reason = startup_refresh_decision(
        store.last_refresh(),
        now=dt.datetime.now(catalog.CT),
        min_age_minutes=startup_refresh_min_age_minutes(),
        scheduler_on=scheduler_enabled(),
        startup_disabled=_truthy_env("DISABLE_STARTUP_REFRESH"),
    )
    if not should_run:
        log.info("startup refresh skipped: %s", reason)
        return False
    if _scheduler is None:
        log.info("startup refresh skipped: scheduler is not running")
        return False
    run_at = dt.datetime.now(catalog.CT) + dt.timedelta(seconds=STARTUP_REFRESH_DELAY_SECONDS)
    _scheduler.add_job(
        run_startup_refresh,
        "date",
        run_date=run_at,
        id="startup-scrape",
        replace_existing=True,
        max_instances=1,
    )
    return True


def run_startup_refresh():
    should_run, reason = startup_refresh_decision(
        store.last_refresh(),
        now=dt.datetime.now(catalog.CT),
        min_age_minutes=startup_refresh_min_age_minutes(),
        scheduler_on=scheduler_enabled(),
        startup_disabled=_truthy_env("DISABLE_STARTUP_REFRESH"),
    )
    if not should_run:
        log.info("startup refresh skipped: %s", reason)
        return {"ok": False, "skipped": True, "reason": reason}
    result = run_refresh()
    if result.get("ok"):
        log.info("startup refresh ran: %s", reason)
    else:
        log.info("startup refresh ran: %s (%s)", reason, result.get("error") or "failed")
    return result


def after_data_change() -> None:
    """Drop rendered pages and rebuild the artist show index after writes."""
    artists.reset_match_memo()
    try:
        artists.rebuild_show_index(store.upcoming_events())
        artists.rebuild_visibility()
    except Exception:
        log.exception("artist show index rebuild failed")
    try:
        venues.sync_page_state()
    except Exception:
        log.exception("venue page state sync failed")
    pagecache.invalidate()


def run_refresh():
    if not _refresh_lock.acquire(blocking=False):
        return {"ok": False, "error": "refresh already running"}
    pagecache.set_refreshing(True)
    try:
        payload = store.refresh_scrapers()
        after_data_change()
        return {"ok": True, "count": payload.get("count"), "generated": payload.get("generated")}
    except Exception as exc:
        log.exception("venue scraper refresh failed")
        return {"ok": False, "error": str(exc)[:300]}
    finally:
        pagecache.set_refreshing(False)
        _refresh_lock.release()


@asynccontextmanager
async def lifespan(app: FastAPI):
    templates.env.globals["cf_beacon_token"] = cf_beacon_token()
    try:
        from anyio.to_thread import current_default_thread_limiter
        current_default_thread_limiter().total_tokens = WORKER_THREADS
    except Exception:
        log.exception("could not cap worker threads")
    assets.ensure_assets()
    db.init_db()
    store.seed_if_empty()
    store.mark_past_events_ended()
    venues.record_public_redirects()
    venues.sync_page_state(launch=True)
    after_data_change()
    start_scheduler()
    schedule_startup_refresh()
    yield
    if _scheduler:
        _scheduler.shutdown(wait=False)


app = FastAPI(title=SITE_NAME, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(BASE / "static")), name="static")


async def _read_body(response: Response) -> bytes:
    body = getattr(response, "body", None)
    if isinstance(body, (bytes, bytearray)):
        return bytes(body)
    chunks = []
    iterator = getattr(response, "body_iterator", None)
    if iterator is None:
        return b""
    async for chunk in iterator:
        if isinstance(chunk, bytes):
            chunks.append(chunk)
        else:
            chunks.append(str(chunk).encode("utf-8"))
    return b"".join(chunks)


def _copy_headers(response: Response) -> dict:
    headers = {}
    for key, value in response.headers.items():
        if key.lower() in {"content-length", "content-encoding"}:
            continue
        headers[key] = value
    return headers


@app.middleware("http")
async def protect_and_cache(request: Request, call_next):
    global _inflight
    path = request.url.path or "/"
    counted = path not in {"/health", "/healthz"}
    if counted:
        with _inflight_lock:
            if _inflight >= MAX_INFLIGHT:
                return PlainTextResponse(
                    "Service Unavailable",
                    status_code=503,
                    headers={"Retry-After": "1", "Cache-Control": "private, no-store"},
                )
            _inflight += 1
    try:
        return await _protect_and_cache(request, call_next)
    finally:
        if counted:
            with _inflight_lock:
                _inflight = max(0, _inflight - 1)


async def _protect_and_cache(request: Request, call_next):
    path = request.url.path or "/"
    if ratelimit.rate_limit_enabled() and not ratelimit.exempt_path(path):
        ip = ratelimit.client_ip(request)
        kind = ratelimit.classify(request.headers.get("user-agent") or "", ip)
        allowed, retry_after = ratelimit.allow(ip, kind)
        if not allowed:
            return PlainTextResponse(
                "Too Many Requests",
                status_code=429,
                headers={"Retry-After": str(retry_after), "Cache-Control": "private, no-store"},
            )

    cacheable = (
        request.method in {"GET", "HEAD"}
        and pagecache.cache_enabled()
        and not pagecache.skip_path(path)
        and not request.query_params.get("flash")
        and not path.startswith("/static/")
    )
    key = pagecache.cache_key(path, request.url.query)
    if cacheable:
        cached = pagecache.get(key)
        if cached:
            headers = dict(cached["headers"])
            if int(cached.get("status") or 0) == 301:
                target = (cached.get("redirect_path") or headers.get("location") or "").split("?")[0]
                headers["location"] = venues.with_tracking(target, request.url.query)
            if pagecache.not_modified(request.headers, etag=cached["etag"], last_modified=cached["last_modified"]):
                return Response(status_code=304, headers=headers)
            body = cached["body"]
            if request.method == "HEAD":
                headers["Content-Length"] = str(len(body))
                body = b""
            return Response(
                content=body,
                status_code=cached["status"],
                headers=headers,
                media_type=cached.get("media_type"),
            )

    response = await call_next(request)
    if path in {"/health", "/healthz"} or path.startswith("/internal") or path.startswith("/admin"):
        response.headers["Cache-Control"] = pagecache.PRIVATE_CACHE_CONTROL
        return response

    if request.method not in {"GET", "HEAD"}:
        return response

    body = await _read_body(response)
    headers = _copy_headers(response)
    media_type = response.media_type
    status = response.status_code
    cache_statuses = {200, 301, 404}
    if status in cache_statuses and not request.query_params.get("flash"):
        etag = pagecache.make_etag(body or str(status).encode("ascii"))
        last_modified = pagecache.http_date()
        headers["ETag"] = etag
        headers["Last-Modified"] = last_modified
        headers["Cache-Control"] = pagecache.cache_control_for_status(path, status)
        if status == 200 and pagecache.not_modified(request.headers, etag=etag, last_modified=last_modified):
            return Response(status_code=304, headers=headers)
        if cacheable:
            stored_headers = dict(headers)
            redirect_path = ""
            if status == 301:
                redirect_path = (stored_headers.get("location") or "").split("?")[0]
                stored_headers["location"] = redirect_path
            pagecache.put(key, {
                "body": body,
                "status": status,
                "headers": stored_headers,
                "media_type": media_type,
                "etag": etag,
                "last_modified": last_modified,
                "redirect_path": redirect_path,
            })
    elif pagecache.skip_path(path):
        headers["Cache-Control"] = pagecache.PRIVATE_CACHE_CONTROL

    if request.method == "HEAD":
        headers["Content-Length"] = str(len(body))
        body = b""
    return Response(content=body, status_code=status, headers=headers, media_type=media_type)


def _venue_search_redirect(request: Request, *, when: str, town: str, q: str, page: int):
    if when or town or not (q or "").strip():
        return None
    target = venues.redirect_search_path(q, page=page if page and page > 1 else 1)
    if not target:
        return None
    return RedirectResponse(venues.with_tracking(target, request.url.query), status_code=301)


def _home_canonical(base: str, listing: dict) -> str:
    page = listing.get("page") or 1
    if listing.get("filters_active"):
        href = listing_href("/", when=listing.get("when") or "", town=listing.get("town") or "", q=listing.get("q") or "", page=page)
        return base + href
    if page > 1:
        return base + f"/upcoming/page/{page}"
    return base + "/"


@app.get("/", response_class=HTMLResponse)
def home(request: Request, when: str = "", town: str = "", q: str = "", page: int = 1):
    redirected = _venue_search_redirect(request, when=when, town=town, q=q, page=page)
    if redirected:
        return redirected
    today = catalog.today_ct()
    upcoming = store.upcoming_events(today)
    listing = listing_payload(upcoming, when=when, town=town, q=q, today=today, page=page)
    venue_search_name = venues.venue_for_search_query(q) if q and (when or town) else ""
    venue_search_href = venues.page_path(venue_search_name) if venue_search_name else ""
    featured = [
        event for event in store.featured_events(today)
        if artists.event_allows_artist_promotion(event)
    ]
    for event in featured:
        listing["date_blocks"][event["date"]] = catalog.date_block(event["date"])
    spotlight = []
    if listing["page"] == 1 and not listing["filters_active"]:
        spotlight = [
            event for event in catalog.weekend_spotlight(upcoming, featured, today=today, limit=3)
            if artists.event_allows_artist_promotion(event)
        ]
        for event in spotlight:
            listing["date_blocks"][event["date"]] = catalog.date_block(event["date"])
    base = public_base(request)
    canonical = _home_canonical(base, listing)
    pagers = pager_links("/", listing, unfiltered_home=not listing["filters_active"])
    return render(
        request, "home.html",
        **listing,
        **pagers,
        featured=featured,
        spotlight=spotlight,
        venue_browse=venues.browse_sections(),
        venue_search_href=venue_search_href,
        venue_search_name=venue_search_name,
        filter_action="/",
        page_slug="",
        home_intro=seo.HOME_INTRO,
        website_jsonld=json_for_script(seo.website_jsonld(base)),
        itemlist_jsonld=json_for_script(seo.item_list_jsonld(listing["events"], base, name="Upcoming Hill Country events")),
        og_title=seo.HOME_TITLE,
        og_description=seo.HOME_DESCRIPTION,
        og_url=canonical,
        canonical=canonical,
    )


@app.get("/upcoming/page/{page}", response_class=HTMLResponse)
def upcoming_page(request: Request, page: int, when: str = "", town: str = "", q: str = ""):
    if page <= 1 and not (when or town or q):
        return RedirectResponse("/", status_code=301)
    return home(request, when=when, town=town, q=q, page=page)


@app.get("/events.json")
def events_json(request: Request):
    today = catalog.today_ct()
    upcoming = store.upcoming_events(today)
    base = public_base(request)
    generated = db.get_meta("last_refresh") or dt.datetime.now(catalog.CT).isoformat(timespec="seconds")
    payload = {
        "generated_at": generated,
        "count": len(upcoming),
        "events": [catalog.public_event_record(event, base) for event in upcoming],
    }
    return JSONResponse(payload)


def _event_slug_or_redirect(slug: str, request: Request | None = None):
    kind, payload = store.resolve_event_request(slug)
    if kind == "redirect":
        query = request.url.query if request is not None else ""
        return RedirectResponse(venues.with_tracking(payload, query), status_code=301)
    if kind != "page" or not payload:
        return None
    return payload


@app.get("/event/{slug}.ics")
def event_ics(request: Request, slug: str):
    resolved = _event_slug_or_redirect(slug, request)
    if isinstance(resolved, RedirectResponse):
        target = resolved.headers.get("location") or ""
        path_only = target.split("?")[0]
        if path_only.startswith("/event/"):
            return RedirectResponse(venues.with_tracking(path_only.rstrip("/") + ".ics", request.url.query), status_code=301)
        return resolved
    event = resolved
    if not event:
        return PlainTextResponse("Event not found", status_code=404)
    page = f"{public_base(request)}/event/{event['slug']}"
    body = catalog.event_ics(event, page)
    return Response(
        body,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{catalog.slugify(event["slug"])}.ics"'},
    )


@app.get("/event/{slug}", response_class=HTMLResponse)
def event_page(request: Request, slug: str):
    resolved = _event_slug_or_redirect(slug, request)
    if isinstance(resolved, RedirectResponse):
        return resolved
    event = resolved
    if not event:
        return render(request, "not_found.html", status_code=404, og_title="Event not found")
    page = f"{public_base(request)}/event/{event['slug']}"
    description = event.get("description") or (
        f"{event['act']} at {event['venue']} on {catalog.format_pretty_date(event['date'])}"
        + (f" · {event['time']}" if event.get("time") else "")
        + f" · {catalog.town_for(event)}"
    )
    place = store.venue_record(event["venue"])
    jsonld = seo.event_jsonld(
        event,
        page_url=page,
        description=description,
        image_url=public_base(request) + "/static/og-image.jpg",
        place=place,
    )
    town_slug = seo.landing_slug_for(event)
    town_page = seo.town_page(town_slug) or {}
    ended = catalog.event_is_ended(event)
    venue_href = venues.venue_page_href(event.get("venue") or "")
    if not venue_href and ended and (event.get("venue") or "") in store.VENUE_META:
        venue_href = "/?q=" + quote(event["venue"])
    breadcrumbs = venues.event_breadcrumb_items(event, public_base(request))
    return render(
        request, "event.html",
        event=event,
        ended=ended,
        venue_href=venue_href,
        breadcrumbs=breadcrumbs,
        pretty_date=catalog.format_pretty_date(event["date"]),
        town=catalog.town_for(event),
        town_slug=town_slug,
        town_label=town_page.get("label") or catalog.town_for(event),
        city=catalog.city_for(event),
        date_block=catalog.date_block(event["date"]),
        ticket=catalog.safe_http_url(event.get("ticket") or ""),
        source=catalog.safe_http_url(event.get("source") or ""),
        matched_artists=artists.match_event(event),
        place=place,
        jsonld=json_for_script(jsonld),
        og_title=f"{event['act']} · {event['venue']}",
        og_description=description,
        og_url=page,
        canonical=page,
        robots="noindex,follow" if catalog.event_ended_noindex(event) else "",
        share_text=f"{event['act']} at {event['venue']} — Hill Country Beat",
    )


def town_page(request: Request, when: str = "", q: str = "", page: int = 1):
    slug = request.url.path.strip("/")
    town = seo.town_page(slug)
    if not town:
        return render(request, "not_found.html", status_code=404, og_title="Event not found")
    venue_name = venues.TOWN_VENUE_REDIRECTS.get(slug)
    filtered = bool(when or q)
    if venue_name and venues.is_published(venue_name) and not filtered:
        target = venues.redirect_search_path(venue_name, page=page if page and page > 1 else 1)
        recorded = venues.lookup_recorded_redirect(venues._history_key("town", slug))
        if recorded and (not page or page <= 1):
            target = recorded
        return RedirectResponse(venues.with_tracking(target, request.url.query), status_code=301)
    today = catalog.today_ct()
    upcoming = store.upcoming_events(today)
    listing = listing_payload(upcoming, when=when, town=slug, q=q, today=today, page=page)
    base = public_base(request)
    path = "/" + slug
    canonical = base + listing_href(path, when=when, q=q, page=listing["page"])
    pagers = pager_links(path, listing)
    luckenbach_venue_href = venues.page_path(venue_name) if venue_name and filtered else ""
    robots = "noindex,follow" if venue_name and filtered else ""
    return render(
        request, "town.html",
        **listing,
        **pagers,
        town_page=town,
        town_venue_links=venues.town_venues(slug),
        luckenbach_venue_href=luckenbach_venue_href,
        robots=robots,
        page_slug=slug,
        filter_action=path,
        website_jsonld=json_for_script(seo.website_jsonld(base)),
        itemlist_jsonld=json_for_script(
            seo.item_list_jsonld(listing["events"], base, name=f"Upcoming events in {town['label']}")
        ),
        og_title=town["title"],
        og_description=town["description"],
        og_url=canonical,
        canonical=canonical,
    )


for _town_slug in seo.LANDING_SLUGS:
    app.add_api_route(
        f"/{_town_slug}",
        town_page,
        methods=["GET"],
        response_class=HTMLResponse,
        name=f"town_{_town_slug}",
    )


def _artist_listing(upcoming, slug: str, today=None):
    today = today or catalog.today_ct()
    filtered = artists.events_for_artist(upcoming, slug)
    grouped, pretty_dates, day_rules, date_blocks = grouped_listing(filtered)
    return {
        "events": filtered,
        "grouped": grouped,
        "pretty_dates": pretty_dates,
        "day_rules": day_rules,
        "date_blocks": date_blocks,
        "filtered_count": len(filtered),
        "when": "",
        "town": "",
        "q": "",
        "page": 1,
        "pages": 1,
        "filters_active": True,
    }


@app.get("/artists", response_class=HTMLResponse)
def artists_page(request: Request):
    today = catalog.today_ct()
    upcoming = store.upcoming_events(today)
    sections = artists.directory_sections(upcoming)
    base = public_base(request)
    return render(
        request, "artists.html",
        artist_sections=sections,
        artists_jsonld=json_for_script(seo.artists_jsonld(sections["artists"], base)),
        og_title=seo.ARTISTS_TITLE,
        og_description=seo.ARTISTS_DESCRIPTION,
        og_url=base + "/artists",
        canonical=base + "/artists",
    )


def _hidden_artist_page(request: Request, artist: dict | None = None):
    name = (artist or {}).get("name") or "This artist"
    return render(
        request,
        "artist_hidden.html",
        status_code=404,
        artist_name=name,
        og_title="Artist not on the calendar",
        og_description="This artist page is off the directory until a Hill Country show is listed again.",
        robots="noindex",
    )


@app.get("/artists/{slug}", response_class=HTMLResponse)
def artist_shows(request: Request, slug: str):
    artist = artists.artist_by_slug(slug)
    if not artist:
        return render(request, "not_found.html", status_code=404, og_title="Artist not found")
    if not artists.artist_is_visible(artist["slug"]):
        return _hidden_artist_page(request, artist)
    today = catalog.today_ct()
    upcoming = store.upcoming_events(today)
    listing = _artist_listing(upcoming, artist["slug"], today=today)
    listing.setdefault("page", 1)
    listing.setdefault("pages", 1)
    listing.setdefault("pager_prev", "")
    listing.setdefault("pager_next", "")
    listing.setdefault("rel_prev", "")
    listing.setdefault("rel_next", "")
    base = public_base(request)
    page = f"{base}/artists/{artist['slug']}"
    description = (
        f"Upcoming {artist['name']} shows on the Hill Country Beat calendar"
        + (f" from {artist['hometown']}" if artist.get("hometown") else "")
        + "."
    )
    return render(
        request, "artist.html",
        **listing,
        artist=artist,
        page_slug="",
        filter_action="/artists/" + artist["slug"],
        itemlist_jsonld=json_for_script(
            seo.item_list_jsonld(listing["events"], base, name=f"Upcoming {artist['name']} shows")
        ),
        og_title=f"{artist['name']} · Hill Country Beat",
        og_description=description,
        og_url=page,
        canonical=page,
    )


@app.get("/venues", response_class=HTMLResponse)
def venues_directory(request: Request):
    sections = store.public_venue_directory()
    rows = [venue for section in sections for venue in section["venues"]]
    base = public_base(request)
    return render(
        request, "venues.html",
        venues=rows,
        venue_sections=sections,
        venues_jsonld=json_for_script(seo.venues_jsonld(rows, base)),
        og_title=seo.VENUES_TITLE,
        og_description=seo.VENUES_DESCRIPTION,
        og_url=base + "/venues",
        canonical=base + "/venues",
    )


def _venue_not_found(request: Request):
    return render(request, "not_found.html", status_code=404, og_title="Venue not found")


def _render_venue_page(request: Request, venue: str, page: int = 1):
    today = catalog.today_ct()
    upcoming = venues.upcoming_for_venue(venue, today)
    requested = page
    page_events, page, pages, total = paginate_events(upcoming, page, size=venues.PAGE_SIZE)
    if requested < 1 or (total and requested > pages) or (not total and requested > 1):
        return _venue_not_found(request)
    grouped, pretty_dates, day_rules, date_blocks = grouped_listing(page_events)
    photos = venues.photos_for(venue)
    weekend = venues.weekend_events(upcoming, today) if page == 1 and total else []
    weekend_more = len(weekend) > venues.WEEKEND_LIMIT
    weekend_shown = weekend[:venues.WEEKEND_LIMIT]
    past = venues.past_for_venue(venue, today) if page == 1 else []
    past_pretty = {event["date"]: catalog.format_pretty_date(event["date"]) for event in past}
    empty = total == 0
    nearby = venues.nearby_venues(venue, empty=empty, today=today) if page == 1 else []
    base = public_base(request)
    canonical = venues.canonical_url(base, venue, page=page)
    year = venues.schedule_year(upcoming, today)
    title = venues.page_title(venue, year=year, page=page, market=venue in venues.MARKET_TITLE_VENUES)
    description = venues.meta_description(venue, empty=empty, page=page)
    breadcrumbs = venues.breadcrumb_items(venue, base)
    jsonld = venues.venue_page_jsonld(
        venue,
        base_url=base,
        events=page_events,
        breadcrumbs=breadcrumbs,
        photos=photos,
    )
    pager_prev = venues.page_path(venue, page=page - 1) if page > 1 else ""
    pager_next = venues.page_path(venue, page=page + 1) if page < pages else ""
    hero = photos.get("hero")
    extra = {}
    if hero:
        extra = {
            "og_image": venues.absolute_static(base, hero["src"]),
            "og_image_alt": hero.get("alt") or venue,
            "og_image_type": hero.get("type") or "image/webp",
            "og_image_width": hero.get("width") or 1600,
            "og_image_height": hero.get("height") or 900,
        }
    town_slug = venues.landing_slug(venue)
    return render(
        request, "venue.html",
        venue_name=venue,
        h1=venues.h1_text(venue),
        intro=venues.intro_sentence(venue),
        place=store.venue_record(venue),
        breadcrumbs=breadcrumbs,
        hero=hero,
        gallery=photos.get("gallery") or [],
        upcoming_total=total,
        grouped=grouped,
        pretty_dates=pretty_dates,
        day_rules=day_rules,
        date_blocks=date_blocks,
        weekend_events=weekend_shown,
        weekend_more=weekend_more,
        weekend_range=venues.weekend_range_label(today),
        next_show=upcoming[0] if upcoming else None,
        past_events=past,
        past_pretty=past_pretty,
        nearby=nearby,
        page=page,
        pages=pages,
        pager_prev=pager_prev,
        pager_next=pager_next,
        rel_prev=pager_prev,
        rel_next=pager_next,
        town_href=venues.town_href(town_slug) if town_slug else "",
        town_label=venues.landing_label(venue),
        venue_jsonld=json_for_script(jsonld),
        og_title=title,
        og_description=description,
        og_url=canonical,
        canonical=canonical,
        robots="index,follow",
        **extra,
    )


@app.get("/venue/{slug}", response_class=HTMLResponse)
@app.get("/venue/{slug}/", response_class=HTMLResponse)
def venue_legacy_redirect(request: Request, slug: str):
    kind, payload = venues.resolve_slug(slug)
    if kind == "page":
        return RedirectResponse(venues.with_tracking(f"/venues/{payload and venues.slug_for(payload)}", request.url.query), status_code=301)
    if kind == "redirect":
        return RedirectResponse(venues.with_tracking(payload, request.url.query), status_code=301)
    return _venue_not_found(request)


@app.get("/venues/{slug}/", response_class=HTMLResponse)
def venue_trailing_slash(request: Request, slug: str):
    kind, payload = venues.resolve_slug(slug)
    if kind == "missing":
        return _venue_not_found(request)
    target = payload if kind == "redirect" else f"/venues/{venues.slug_for(payload)}"
    return RedirectResponse(venues.with_tracking(target, request.url.query), status_code=301)


@app.get("/venues/{slug}/page/{page}", response_class=HTMLResponse)
def venue_page_number(request: Request, slug: str, page: str):
    kind, payload = venues.resolve_slug(slug)
    try:
        page_num = int(page)
    except (TypeError, ValueError):
        return _venue_not_found(request)
    if kind == "redirect":
        suffix = "" if page_num <= 1 else f"/page/{page_num}"
        return RedirectResponse(venues.with_tracking(payload + suffix, request.url.query), status_code=301)
    if kind != "page":
        return _venue_not_found(request)
    if page_num <= 1:
        return RedirectResponse(venues.with_tracking(venues.page_path(payload), request.url.query), status_code=301)
    upcoming = venues.upcoming_for_venue(payload)
    pages = max(1, (len(upcoming) + venues.PAGE_SIZE - 1) // venues.PAGE_SIZE) if upcoming else 1
    if not upcoming or page_num > pages:
        return _venue_not_found(request)
    return _render_venue_page(request, payload, page=page_num)


@app.get("/venues/{slug}", response_class=HTMLResponse)
def venue_page(request: Request, slug: str):
    kind, payload = venues.resolve_slug(slug)
    if kind == "redirect":
        page_raw = request.query_params.get("page") or "1"
        target = payload
        try:
            page_num = int(page_raw)
        except (TypeError, ValueError):
            page_num = 1
        if page_num > 1:
            venue = venues.known_venue_for_slug(payload.rsplit("/", 1)[-1])
            if venue:
                target = venues.redirect_search_path(venue, page=page_num)
        return RedirectResponse(venues.with_tracking(target, request.url.query), status_code=301)
    if kind != "page":
        return _venue_not_found(request)
    return _render_venue_page(request, payload, page=1)


@app.get("/submit", response_class=HTMLResponse)
def submit_form(request: Request):
    return render(
        request, "submit.html",
        towns=[t[0] for t in catalog.TOWNS],
        og_title=seo.SUBMIT_TITLE,
        og_description=seo.SUBMIT_DESCRIPTION,
        og_url=public_base(request) + "/submit",
        canonical=public_base(request) + "/submit",
    )


@app.post("/submit")
def submit_event(
    request: Request,
    title: str = Form(""),
    date: str = Form(""),
    start_time: str = Form(""),
    venue: str = Form(""),
    town: str = Form(""),
    category: str = Form(""),
    price: str = Form(""),
    ticket_url: str = Form(""),
    description: str = Form(""),
    submitter_email: str = Form(""),
    company_website: str = Form(""),
):
    if company_website.strip():
        return RedirectResponse("/submit?flash=Thanks,+we+received+your+event.&kind=ok", status_code=303)
    errors = []
    title, venue, town = title.strip(), venue.strip(), town.strip()
    submitter_email = submitter_email.strip()
    if len(title) < 3:
        errors.append("Add an event title.")
    try:
        dt.date.fromisoformat(date)
    except ValueError:
        errors.append("Use a valid date.")
    if len(venue) < 2:
        errors.append("Add a venue.")
    if town not in {t[0] for t in catalog.TOWNS}:
        errors.append("Choose a town.")
    if not store.valid_email(submitter_email):
        errors.append("Add a valid email.")
    ticket_url = ticket_url.strip()
    if ticket_url and not catalog.safe_http_url(ticket_url):
        errors.append("Ticket links must start with http:// or https://.")
    if errors:
        return render(
            request, "submit.html", status_code=400,
            towns=[t[0] for t in catalog.TOWNS],
            errors=errors,
            form={
                "title": title, "date": date, "start_time": start_time, "venue": venue,
                "town": town, "category": category, "price": price, "ticket_url": ticket_url,
                "description": description, "submitter_email": submitter_email,
            },
            og_title=seo.SUBMIT_TITLE,
            og_description=seo.SUBMIT_DESCRIPTION,
            canonical=public_base(request) + "/submit",
            og_url=public_base(request) + "/submit",
        )
    store.add_submission({
        "title": title, "date": date, "start_time": start_time.strip(), "venue": venue,
        "town": town, "category": category.strip() or "Music", "price": price.strip(),
        "ticket_url": ticket_url, "description": description.strip(),
        "submitter_email": submitter_email.lower(),
    })
    return RedirectResponse("/submit?flash=Thanks.+Your+event+is+in+review.&kind=ok", status_code=303)


@app.get("/subscribe")
def subscribe_page():
    return RedirectResponse("/#thursday-picks", status_code=302)


@app.post("/subscribe")
def subscribe(
    request: Request,
    background_tasks: BackgroundTasks,
    email: str = Form(""),
    website: str = Form(""),
):
    next_url = request.headers.get("referer") or "/"
    if website.strip():
        return RedirectResponse("/?flash=Thanks.+Watch+for+Thursday+picks.&kind=ok", status_code=303)
    ok, message = store.add_subscriber(email)
    if ok:
        background_tasks.add_task(sync_subscriber_to_beehiiv, (email or "").strip().lower())
    kind = "ok" if ok else "err"
    dest = "/?flash=" + message.replace(" ", "+") + "&kind=" + kind
    if "submit" in next_url:
        dest = "/submit?flash=" + message.replace(" ", "+") + "&kind=" + kind
    return RedirectResponse(dest, status_code=303)


@app.get("/sponsor", response_class=HTMLResponse)
def sponsor_form(request: Request):
    return render(
        request, "sponsor.html",
        og_title="Feature an Event · Hill Country Beat",
        og_description="Ask about featuring a Hill Country show or venue.",
        og_url=public_base(request) + "/sponsor",
        canonical=public_base(request) + "/sponsor",
    )


@app.post("/sponsor")
def sponsor_inquiry(
    request: Request,
    name: str = Form(""),
    email: str = Form(""),
    business: str = Form(""),
    message: str = Form(""),
    company_website: str = Form(""),
):
    if company_website.strip():
        return RedirectResponse("/sponsor?flash=Thanks,+we+will+be+in+touch.&kind=ok", status_code=303)
    name, email, business, message = name.strip(), email.strip(), business.strip(), message.strip()
    errors = []
    if len(name) < 2:
        errors.append("Add your name.")
    if not store.valid_email(email):
        errors.append("Add a valid email.")
    if len(message) < 8:
        errors.append("Tell us a little about the event or venue.")
    if errors:
        return render(request, "sponsor.html", status_code=400, errors=errors, og_title="Feature an Event · Hill Country Beat")
    store.add_inquiry(name, email.lower(), business, message)
    return RedirectResponse("/sponsor?flash=Thanks.+We+will+follow+up+shortly.&kind=ok", status_code=303)


def _admin_locked(request: Request | None = None):
    if request is None:
        return HTMLResponse(
            "<!doctype html><title>Admin locked</title><p>Admin is locked until ADMIN_TOKEN is set.</p>",
            status_code=503,
        )
    return render(
        request, "admin_gate.html", status_code=503,
        gate_title="Admin is locked",
        gate_lede="Set ADMIN_TOKEN to open the newsroom.",
        show_login=False,
        robots="noindex,nofollow",
        og_title="Admin · Hill Country Beat",
    )


def _admin_denied(request: Request | None = None):
    if request is None:
        return HTMLResponse(
            "<!doctype html><title>Admin</title><form method='post' action='/admin/login'>"
            "<p>Enter the admin token.</p><input type='password' name='token'>"
            "<button type='submit'>Unlock</button></form>",
            status_code=401,
        )
    return render(
        request, "admin_gate.html", status_code=401,
        gate_title="Admin",
        gate_lede="Enter the admin token.",
        show_login=True,
        robots="noindex,nofollow",
        og_title="Admin · Hill Country Beat",
    )


@app.get("/admin", response_class=HTMLResponse)
def admin(request: Request):
    if not admin_token():
        return _admin_locked(request)
    if not admin_ok(request):
        return _admin_denied(request)
    today = catalog.today_ct()
    events = store.upcoming_events(today)
    return render(
        request, "admin.html",
        pending=store.pending_submissions(),
        events=events,
        featured=store.featured_events(today),
        subscribers=store.subscribers(),
        inquiries=store.inquiries(),
        venues=store.venue_health_rows(),
        last_refresh=db.get_meta("last_refresh"),
        og_title="Admin · Hill Country Beat",
        robots="noindex,nofollow",
    )


@app.post("/admin/login")
def admin_login(request: Request, token: str = Form("")):
    if not admin_token():
        return _admin_locked(request)
    if not token or not hmac.compare_digest(token, admin_token()):
        return _admin_denied(request)
    resp = RedirectResponse("/admin", status_code=303)
    resp.set_cookie(
        "hcb_admin",
        token,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        max_age=60 * 60 * 12,
    )
    return resp


@app.post("/admin/submissions/{sub_id}/approve")
def admin_approve(request: Request, sub_id: int, token: str = Form("")):
    if not admin_token():
        return _admin_locked(request)
    if not admin_ok(request, token):
        return _admin_denied(request)
    store.approve_submission(sub_id)
    after_data_change()
    return RedirectResponse("/admin?flash=Submission+approved.&kind=ok", status_code=303)


@app.post("/admin/submissions/{sub_id}/reject")
def admin_reject(request: Request, sub_id: int, token: str = Form("")):
    if not admin_token():
        return _admin_locked(request)
    if not admin_ok(request, token):
        return _admin_denied(request)
    store.reject_submission(sub_id)
    return RedirectResponse("/admin?flash=Submission+rejected.&kind=ok", status_code=303)


@app.post("/admin/events/{event_id}/feature")
def admin_feature(request: Request, event_id: int, featured: str = Form("1"), token: str = Form("")):
    if not admin_token():
        return _admin_locked(request)
    if not admin_ok(request, token):
        return _admin_denied(request)
    ok, message = store.set_featured(event_id, featured == "1")
    if ok:
        after_data_change()
    kind = "ok" if ok else "err"
    return RedirectResponse("/admin?flash=" + message.replace(" ", "+") + "&kind=" + kind, status_code=303)


@app.get("/admin/subscribers.csv")
def admin_csv(request: Request):
    if not admin_token():
        return _admin_locked(request)
    if not admin_ok(request):
        return _admin_denied(request)
    return Response(
        store.subscribers_csv(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="hillcountrybeat-subscribers.csv"'},
    )


@app.post("/admin/refresh")
def admin_refresh(request: Request, token: str = Form("")):
    if not admin_token():
        return _admin_locked(request)
    if not admin_ok(request, token):
        return _admin_denied(request)
    result = run_refresh()
    if not result.get("ok"):
        return RedirectResponse("/admin?flash=Refresh+already+running.&kind=err", status_code=303)
    return RedirectResponse("/admin?flash=Scrapers+refreshed.&kind=ok", status_code=303)


@app.post("/internal/refresh")
def internal_refresh(request: Request):
    if not admin_token():
        return JSONResponse({"error": "ADMIN_TOKEN unset"}, status_code=503)
    if not admin_ok(request):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    return JSONResponse(run_refresh())


@app.get("/llms.txt")
def llms_txt(request: Request):
    return PlainTextResponse(
        seo.llms_txt(public_base(request)),
        media_type="text/plain; charset=utf-8",
    )


@app.get("/robots.txt")
def robots(request: Request):
    return PlainTextResponse(
        seo.robots_txt(public_base(request)),
        media_type="text/plain; charset=utf-8",
    )


@app.get("/sitemap.xml")
def sitemap(request: Request):
    base = public_base(request)
    upcoming = store.upcoming_events()
    lastmod = seo.sitemap_lastmod(db.get_meta("last_refresh"), upcoming)
    urls = ["/", "/venues", "/artists", "/submit", "/sponsor"]
    urls.extend("/" + slug for slug in seo.LANDING_SLUGS if slug != "luckenbach")
    urls.extend("/artists/" + artist["slug"] for artist in artists.visible_artists())
    _page_events, _page, pages, _total = paginate_events(upcoming, 1)
    for page_num in range(2, pages + 1):
        urls.append(f"/upcoming/page/{page_num}")
    for event in upcoming:
        if event.get("status") and event.get("status") != "live":
            continue
        urls.append("/event/" + event["slug"])
    parts = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    directory_lastmod = lastmod
    try:
        venue_rows = venues.published_sitemap_rows()
        if venue_rows:
            directory_lastmod = max(row["lastmod"] for row in venue_rows)
    except Exception:
        log.exception("venue sitemap rows failed")
        venue_rows = []
    for path in urls:
        stamp = directory_lastmod if path == "/venues" else lastmod
        parts.append(f"<url><loc>{base}{path}</loc><lastmod>{stamp}</lastmod></url>")
    for row in venue_rows:
        parts.append(f"<url><loc>{base}{row['path']}</loc><lastmod>{row['lastmod']}</lastmod></url>")
    parts.append("</urlset>")
    return Response("\n".join(parts), media_type="application/xml")


@app.get("/og.png")
def og_png():
    assets.ensure_assets()
    return Response((BASE / "static" / "og.png").read_bytes(), media_type="image/png")


@app.get("/og.jpg")
def og_jpg():
    path = BASE / "static" / "og.jpg"
    if not path.exists():
        assets.ensure_assets()
    return Response(path.read_bytes(), media_type="image/jpeg")


@app.get("/favicon.ico")
def favicon():
    assets.ensure_assets()
    return Response((BASE / "static" / "favicon.ico").read_bytes(), media_type="image/x-icon")


@app.get("/apple-touch-icon.png")
def apple_icon():
    assets.ensure_assets()
    return Response((BASE / "static" / "apple-touch-icon.png").read_bytes(), media_type="image/png")


def _health_payload():
    db.ping()
    return {
        "status": "ok",
        "database": "ok",
        "upcoming": len(store.upcoming_events()),
    }


@app.get("/health")
def health():
    try:
        return _health_payload()
    except Exception:
        log.exception("health check failed")
        return JSONResponse({"status": "error", "database": "unreachable"}, status_code=503)


@app.get("/healthz")
def healthz():
    return health()
