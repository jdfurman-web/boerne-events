import time

import artists
import catalog
import db
import pagecache
import ratelimit
import store


def _enable_cache(monkeypatch):
    monkeypatch.setenv("HCB_PAGE_CACHE", "1")
    pagecache.invalidate()


def _enable_limit(monkeypatch):
    monkeypatch.setenv("HCB_RATE_LIMIT", "1")
    ratelimit.reset()
    monkeypatch.setattr(ratelimit, "_reverse_dns_ok", lambda ip, suffixes: False)


def test_homepage_paginates_and_keeps_seo(client):
    upcoming = store.upcoming_events()
    home = client.get("/")
    assert home.status_code == 200
    html = home.text
    cards = html.count('class="card"')
    assert cards <= 60
    assert cards >= 1
    assert 'rel="canonical" href="http://testserver/"' in html
    assert '"@type": "ItemList"' in html
    if len(upcoming) > 60:
        assert cards == 60
        assert 'href="/upcoming/page/2"' in html
        assert "More upcoming events" in html
        assert 'rel="next"' in html
        page2 = client.get("/upcoming/page/2")
        assert page2.status_code == 200
        assert page2.text.count('class="card"') >= 1
        assert 'rel="canonical" href="http://testserver/upcoming/page/2"' in page2.text
        first_slug = upcoming[0]["slug"]
        later_slug = upcoming[60]["slug"]
        assert f"/event/{first_slug}" in html
        assert f"/event/{later_slug}" not in html
        assert f"/event/{later_slug}" in page2.text
        query_page = client.get("/?page=2")
        assert query_page.status_code == 200
        assert f"/event/{later_slug}" in query_page.text
        sitemap = client.get("/sitemap.xml").text
        assert "/upcoming/page/2</loc>" in sitemap
        assert f"/event/{later_slug}</loc>" in sitemap
    redirected = client.get("/upcoming/page/1", follow_redirects=False)
    assert redirected.status_code == 301
    assert redirected.headers["location"] == "/"


def test_artists_directory_is_fast_and_matches_live_counts(client):
    upcoming = store.upcoming_events()
    started = time.perf_counter()
    sections = artists.directory_sections(upcoming)
    elapsed = time.perf_counter() - started
    assert elapsed < 1.0, elapsed
    two_tons = next(row for row in sections["locals"] if row["slug"] == "two-tons-of-steel")
    live = artists.events_for_artist(upcoming, "two-tons-of-steel")
    assert two_tons["show_count"] == len(live)

    started = time.perf_counter()
    response = client.get("/artists")
    elapsed = time.perf_counter() - started
    assert response.status_code == 200
    assert elapsed < 1.0, elapsed
    assert "Local artists" in response.text


def test_page_cache_invalidates_after_refresh_and_serves_304(client, monkeypatch):
    _enable_cache(monkeypatch)
    first = client.get("/")
    assert first.status_code == 200
    assert "max-age=120" in first.headers.get("cache-control", "")
    assert "stale-while-revalidate" in first.headers.get("cache-control", "")
    etag = first.headers.get("etag")
    last_modified = first.headers.get("last-modified")
    assert etag
    assert last_modified

    cached = client.get("/")
    assert cached.status_code == 200
    assert cached.text == first.text
    assert cached.headers.get("etag") == etag

    conditional = client.get("/", headers={"If-None-Match": etag})
    assert conditional.status_code == 304
    assert conditional.content == b""

    modified = client.get("/", headers={"If-Modified-Since": last_modified})
    assert modified.status_code == 304

    feed = client.get("/events.json")
    assert feed.status_code == 200
    assert "max-age=180" in feed.headers.get("cache-control", "")
    feed_304 = client.get("/events.json", headers={"If-None-Match": feed.headers["etag"]})
    assert feed_304.status_code == 304

    health = client.get("/health")
    assert health.status_code == 200
    assert "no-store" in health.headers.get("cache-control", "")
    admin = client.get("/admin")
    assert "no-store" in admin.headers.get("cache-control", "")
    internal = client.post("/internal/refresh", headers={"X-Admin-Token": "wrong"})
    assert internal.status_code == 401
    assert "no-store" in internal.headers.get("cache-control", "")

    marker = "Cache Invalidation Barn Dance"
    db.execute(
        """INSERT INTO events(slug, date, venue, area, group_name, category, act, time, ticket, source,
           price, description, origin, status, featured, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?, 'scrape', 'live', 0, ?)""",
        (
            "cache-invalidation-barn-dance",
            catalog.today_ct().isoformat(),
            "Gruene Hall",
            "Gruene",
            "Gruene / New Braunfels",
            "Music",
            marker,
            "8pm",
            "",
            "",
            "Free",
            "",
            store.now_iso(),
        ),
    )
    stale = client.get("/")
    assert marker not in stale.text

    import app as appmod

    appmod.after_data_change()
    fresh = client.get("/")
    assert marker in fresh.text
    assert fresh.headers.get("etag") != etag


def test_cached_pages_still_serve_during_refresh(client, monkeypatch):
    _enable_cache(monkeypatch)
    first = client.get("/artists")
    assert first.status_code == 200
    pagecache.set_refreshing(True)
    try:
        during = client.get("/artists")
        assert during.status_code == 200
        assert during.text == first.text
        assert during.headers.get("etag") == first.headers.get("etag")
    finally:
        pagecache.set_refreshing(False)


def test_rate_limit_429_exemptions_and_health(client, monkeypatch):
    _enable_limit(monkeypatch)
    headers = {"User-Agent": "Mozilla/5.0 HillCountryReader", "X-Forwarded-For": "203.0.113.10"}
    last = None
    for _ in range(ratelimit.BROWSER_BURST):
        last = client.get("/", headers=headers)
        assert last.status_code == 200
    blocked = client.get("/", headers=headers)
    assert blocked.status_code == 429
    assert blocked.headers.get("retry-after")
    assert int(blocked.headers["retry-after"]) >= 1

    health = client.get("/health", headers=headers)
    assert health.status_code == 200
    healthz = client.get("/healthz", headers=headers)
    assert healthz.status_code == 200

    bot_headers = {"User-Agent": "python-requests/2.32", "X-Forwarded-For": "203.0.113.20"}
    for _ in range(ratelimit.BOT_BURST):
        assert client.get("/venues", headers=bot_headers).status_code == 200
    bot_blocked = client.get("/venues", headers=bot_headers)
    assert bot_blocked.status_code == 429
    assert bot_blocked.headers.get("retry-after")

    google = {
        "User-Agent": "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
        "X-Forwarded-For": "203.0.113.30",
    }
    for _ in range(ratelimit.BROWSER_BURST + 5):
        assert client.get("/events.json", headers=google).status_code == 200

    ai = {"User-Agent": "Mozilla/5.0 (compatible; PerplexityBot/1.0)", "X-Forwarded-For": "203.0.113.40"}
    for _ in range(ratelimit.BROWSER_BURST + 5):
        assert client.get("/artists", headers=ai).status_code == 200

    bing = {"User-Agent": "Mozilla/5.0 (compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm)", "X-Forwarded-For": "203.0.113.50"}
    for _ in range(ratelimit.BROWSER_BURST + 5):
        assert client.get("/venues", headers=bing).status_code == 200


def test_cache_key_ignores_unknown_query_params_and_stays_bounded(client, monkeypatch):
    _enable_cache(monkeypatch)
    first = client.get("/")
    assert first.status_code == 200
    junk = client.get("/?utm_source=crawl&fbclid=abc&when=&q=")
    assert junk.status_code == 200
    assert junk.headers.get("etag") == first.headers.get("etag")
    assert pagecache.cache_key("/", "q=band&utm_source=x&when=weekend") == "/?q=band&when=weekend"
    assert pagecache.cache_key("/events.json", "cachebust=1") == "/events.json"
    assert pagecache.stats()["entries"] == 1

    pagecache.invalidate()
    for index in range(pagecache.MAX_ENTRIES + 25):
        pagecache.put(f"/probe/{index}", {
            "body": b"x" * 32,
            "status": 200,
            "headers": {},
            "media_type": "text/plain",
            "etag": '"x"',
            "last_modified": "now",
        })
    stats = pagecache.stats()
    assert stats["entries"] <= pagecache.MAX_ENTRIES
    assert stats["bytes"] <= pagecache.MAX_BYTES
    assert pagecache.get("/probe/0") is None
    assert pagecache.get(f"/probe/{pagecache.MAX_ENTRIES + 24}") is not None


def test_client_ip_uses_rightmost_forwarded_hop():
    class _Client:
        host = "10.0.0.8"

    class _Request:
        def __init__(self, forwarded, real_ip=""):
            self.headers = {"x-forwarded-for": forwarded, "x-real-ip": real_ip}
            self.client = _Client()

    assert ratelimit.client_ip(_Request("1.1.1.1, 203.0.113.9")) == "203.0.113.9"
    assert ratelimit.client_ip(_Request("198.51.100.7, 10.0.0.4")) == "198.51.100.7"
    assert ratelimit.client_ip(_Request("spoofed, 192.0.2.44")) == "192.0.2.44"


def test_rate_limit_keys_off_render_appended_client_ip(client, monkeypatch):
    _enable_limit(monkeypatch)
    ua = {"User-Agent": "Mozilla/5.0 HillCountryReader"}
    for _ in range(ratelimit.BROWSER_BURST):
        headers = {**ua, "X-Forwarded-For": "9.9.9.9, 203.0.113.77"}
        assert client.get("/venues", headers=headers).status_code == 200
    blocked = client.get("/venues", headers={**ua, "X-Forwarded-For": "8.8.8.8, 203.0.113.77"})
    assert blocked.status_code == 429
    other = client.get("/venues", headers={**ua, "X-Forwarded-For": "9.9.9.9, 203.0.113.78"})
    assert other.status_code == 200


def test_rate_limit_dicts_are_capped(monkeypatch):
    ratelimit.reset()
    monkeypatch.setattr(ratelimit, "MAX_TRACKED_IPS", 8)
    for index in range(20):
        ratelimit.allow(f"203.0.113.{index}", "browser")
        ratelimit._dns_cache[f"203.0.113.{index}"] = (time.monotonic() + 60, False)
        ratelimit._trim_lru(ratelimit._dns_cache, ratelimit.MAX_TRACKED_IPS)
    counts = ratelimit.tracked_counts()
    assert counts["buckets"] <= 8
    assert counts["dns"] <= 8
    ratelimit.reset()


def test_link_preview_fetchers_use_generous_crawler_tier(client, monkeypatch):
    _enable_limit(monkeypatch)
    preview_agents = (
        "facebookexternalhit/1.1",
        "meta-externalagent/1.1",
        "Facebot",
        "Twitterbot/1.0",
        "Applebot/0.1",
        "Slackbot-LinkExpanding 1.0 (+https://api.slack.com/robots)",
        "LinkedInBot/1.0",
        "Discordbot/2.0",
        "WhatsApp/2.23.20.0",
        "TelegramBot (like TwitterBot)",
    )
    for agent in preview_agents:
        assert ratelimit.classify(agent, "203.0.113.90") == "crawler", agent
        assert ratelimit.looks_like_bot(agent) is False, agent

    facebook = {"User-Agent": "facebookexternalhit/1.1", "X-Forwarded-For": "203.0.113.91"}
    twitter = {"User-Agent": "Twitterbot/1.0", "X-Forwarded-For": "203.0.113.92"}
    for _ in range(30):
        assert client.get("/", headers=facebook).status_code == 200
        assert client.get("/", headers=twitter).status_code == 200


def test_verified_googlebot_is_exempt(client, monkeypatch):
    _enable_limit(monkeypatch)
    monkeypatch.setattr(ratelimit, "_reverse_dns_ok", lambda ip, suffixes: True)
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
        "X-Forwarded-For": "66.249.66.1",
    }
    for _ in range(ratelimit.CRAWLER_BURST + 5):
        assert client.get("/", headers=headers).status_code == 200
