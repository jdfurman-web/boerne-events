#!/usr/bin/env python3
"""Hill Country Beat events scraper (pure Python, daily).

Pulls deterministic iCal / JSON / HTML / Tribe REST sources for every tracked
venue, writes events.json with per-venue health metadata, and never blanks the
page when a single source fails: unexpired rows from the previous events.json
are kept.
"""
from __future__ import annotations

import datetime as dt
import html as htmlmod
import io
import json
import pathlib
import re
import sys
import traceback
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import catalog

BASE = pathlib.Path(__file__).parent
HORIZON_DAYS = 50
CT = ZoneInfo("America/Chicago")
SITE_SOURCE_NOTE = "official venue calendar"

UA_CHROME = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
UA_BOT = "Mozilla/5.0 (BoerneEventsBot; +https://jdfurman-web.github.io/boerne-events/)"
UA_HCB = "Mozilla/5.0 (compatible; HillCountryBeat/2.0; +https://hillcountrybeat.com)"

AREA_GROUP = {
    "Boerne": "Boerne",
    "Comfort": "Comfort",
    "Gruene": "Gruene / New Braunfels",
    "New Braunfels": "Gruene / New Braunfels",
    "Helotes": "Helotes",
    "Bandera": "Bandera",
    "Luckenbach": "Luckenbach",
    "Fredericksburg": "Fredericksburg",
    "Albert · near Fredericksburg": "Fredericksburg",
    "San Antonio - Pearl": "North SA",
    "San Antonio – Pearl": "North SA",
    "San Antonio – near Pearl": "North SA",
    "San Antonio – San Pedro": "North SA",
}

MUSIC_HINTS = [
    "tribute", "band", "concert", "live music", "country club",
    "jazz", "buffett", "mccoy", "americana", "acoustic",
]

ICAL_VENUES = [
    {
        "venue": "Gruene Hall", "area": "Gruene", "category": "Music",
        "url": "https://gruenehall.com/events/?ical=1",
        "rest_url": "https://gruenehall.com/wp-json/tribe/events/v1/events",
        "html_fallback": "https://gruenehall.com/events/",
        "exclude": ["dance lesson", "two step lesson", "two-step lesson",
                    "line dance", "swing dance", "yoga", "schlather day",
                    "trivia", "bingo", "market"],
    },
    {
        "venue": "Brauntex Theatre", "area": "New Braunfels", "category": "Theater/Arts",
        "url": "https://brauntex.org/events/?ical=1",
        "rest_url": "https://brauntex.org/wp-json/tribe/events/v1/events",
        "exclude": ["camp", "rental", "private"],
    },
    {
        "venue": "The Pearl", "area": "San Antonio – Pearl", "category": "Festival/Market",
        "url": "https://events.atpearl.com/events/?ical=1",
        "rest_url": "https://events.atpearl.com/wp-json/tribe/events/v1/events",
        "include": ["farmers market", "makers market", "night market", "sternewirth"],
        "include_loc": ["stable hall", "sternewirth"],
        "exclude": ["two-step", "two step", "latin dance", "watch party", "yoga",
                    "boot camp", "bootcamp", "cycle", "fitness", "tasting",
                    "otto", "happy hour", "class at", "pasta",
                    "vinyl series", "ice cream", "launch party", "showdown",
                    "aperitivo", "world cup", "ice rink", "run club"],
    },
    {
        "venue": "The Bevy Hotel", "area": "Boerne", "category": "Music",
        "url": "https://theboernelife.com/venue/the-bevy-hotel-boerne/?ical=1",
        "html_fallback": "https://theboernelife.com/venue/the-bevy-hotel-boerne/",
        "exclude": ["first look", "luncheon", "preview", "the vistas", "trivia",
                    "job fair", "career", "chamber", "farmers market"],
        "retag_market": ["market", "festival", "celebration", "tasting", "brunch"],
        "ua": UA_BOT,
    },
    {
        "venue": "The Dodging Duck Brewhaus", "area": "Boerne", "category": "Music",
        "url": "https://theboernelife.com/venue/the-dodging-duck-brewhaus/?ical=1",
        "html_fallback": "https://theboernelife.com/venue/the-dodging-duck-brewhaus/",
        "exclude": ["trivia", "private", "closed", "farmers market"],
        "retag_market": ["market", "festival", "celebration", "tasting", "brunch"],
        "default_price": "Free",
        "ua": UA_BOT,
    },
    {
        "venue": "Singing Water Vineyards", "area": "Comfort", "category": "Music",
        "url": "https://theboernelife.com/venue/singing-water-vineyards/?ical=1",
        "html_fallback": "https://theboernelife.com/venue/singing-water-vineyards/",
        "exclude": ["trivia", "private", "farmers market"],
        "retag_market": ["market", "festival", "celebration", "burger", "tasting", "brunch"],
        "ua": UA_BOT,
    },
    {
        "venue": "Krause's Cafe", "area": "New Braunfels", "category": "Music",
        "url": "https://krausescafe.com/events/?ical=1",
        "rest_url": "https://krausescafe.com/wp-json/tribe/events/v1/events",
        "html_fallback": "https://krausescafe.com/events/list/",
        "exclude": [],
        "retag_market": ["karaoke"],
        "ua": UA_HCB,
    },
]

COMFORT_ICS = "https://www.comfortchamber.com/events/calendar"
COMFORT_KEEP = {
    "cocky rooster": ("Cocky Rooster Bar", "Comfort", "Music"),
    "8th street": ("8th Street Market", "Comfort", "Festival/Market"),
    "bending branch": ("Bending Branch Winery", "Comfort", "Festival/Market"),
}
COMFORT_SKIP_LOC = [
    "singing water", "siobhain", "library", "isd", "comfort public",
    "historic district", "historic downtown", "cemetery", "chamber",
]
COMFORT_SKIP_TITLE = [
    "isd board", "story time", "storytime", "chamber mixer", "chamber office",
    "wreaths across", "library", "closed for", "office closed",
]

FLOORES_URL = "https://www.prekindle.com/events/john-t-floores-country-store"
GRUENE_PREKINDLE_URL = "https://www.prekindle.com/events/gruene-hall-presents"
GRUENE_IMPERSONATE = ("chrome", "safari", "firefox")
# Visit Boerne publishes The Bevy and Dodging Duck music nights on Timely.
VISIT_BOERNE_CALENDAR = "https://events.timely.fun/e6hnx1k2"
VISIT_BOERNE_TIMELY_CALENDAR_ID = "54730033"
VISIT_BOERNE_TIMELY_API = (
    "https://timelyapp.time.ly/api/calendars/%s/events" % VISIT_BOERNE_TIMELY_CALENDAR_ID
)
# Public client key shipped in the Visit Boerne Timely calendar frontend.
VISIT_BOERNE_TIMELY_API_KEY = "c6e5e0363b5925b28552de8805464c66f25ba0ce"
SAMS_URL = "https://samsburgerjoint.com/wp-json/wp/v2/pages?slug=calendar"
FREEROAM_URL = "https://www.freeroambrewing.com/events"
SIOBHAIN_URL = "https://shoppingwithsiobhain.com/events"
WHITEWATER_URL = "https://www.whitewaterrocks.com/upcoming-shows"
TAPATIO_URL = "https://www.tapatiosprings.com/event-calendar/"
TAPATIO_REST = "https://www.tapatiosprings.com/wp-json/tribe/events/v1/events"
TAPATIO_MUSIC_ICAL = "https://www.tapatiosprings.com/tec-events/category/music/?ical=1"
TAPATIO_CFG = {
    "venue": "Tapatio Springs Resort",
    "area": "Boerne",
    "category": "Music",
    "url": TAPATIO_URL,
    "rest_url": TAPATIO_REST,
    "exclude": ["happy hour", "bootcamp", "boot camp", "stretch", "yoga", "trivia"],
}
BENDING_BRANCH_VENUE = "Bending Branch Winery"
BENDING_BRANCH_URL = "https://bendingbranch.com/events"
PEARL_VENUE = "The Pearl"
PEARL_EVENTS_URL = "https://events.atpearl.com/events/"
PEARL_REST = "https://events.atpearl.com/wp-json/tribe/events/v1/events"
STABLE_HALL_CALENDAR = "https://www.stablehall.com/calendar"
LONGHORN_LOCATION_URL = "https://www.banderacowboycapital.com/location/the-longhorn"
WILDHORSE_LOCATION_URL = "https://www.banderacowboycapital.com/location/wild-horse-saloon"
EVENT_OVERRIDES_PATH = BASE / "data" / "event_overrides.json"
CAVE_URL = "https://www.cavewithoutaname.com/event-calendar"
MARKET_DAYS_URL = "https://boernemarketdays.com/"
ELEVENTH_STREET_URL = "https://11thstreetcowboybar.com/event-schedule/"
ELEVENTH_STREET_VENUE = "11th Street Cowboy Bar"
FLYING_L_VENUE = "Flying L Ranch Resort — Wild West Bar & Grill"
FLYING_L_REST = "https://flyingl.com/wp-json/tribe/events/v1/events"
FLYING_L_CALENDAR = "https://flyingl.com/events-calendar/"
FLYING_L_CFG = {
    "venue": FLYING_L_VENUE,
    "area": "Bandera",
    "category": "Music",
    "url": FLYING_L_CALENDAR,
    "rest_url": FLYING_L_REST,
    "exclude": ["no live music tonight"],
}
VISIT_BANDERA_WEEKLY_URL = "https://www.banderacowboycapital.com/p/events/weekly-calendar"
ARKEY_BLUE_VENUE = "Arkey Blue's Silver Dollar"
LONGHORN_VENUE = "The Longhorn at Way Back Texas"
ICE_HAUS_VENUE = "First National Ice Haus"
WILDHORSE_VENUE = "Wildhorse Saloon"
VISIT_BANDERA_VENUES = [
    ARKEY_BLUE_VENUE,
    LONGHORN_VENUE,
    ICE_HAUS_VENUE,
    WILDHORSE_VENUE,
]
LUCKENBACH_VENUE = "Luckenbach Texas"
LUCKENBACH_AREA = "Luckenbach"
LUCKENBACH_CALENDAR = "https://www.luckenbachtexas.com/calendar"
LUCKENBACH_FEED = (
    "https://holdmyticket.com/feeds/feed.php?hide_wrapper=true"
    "&apikey=cad069c20e95be17f98c71505c33ed95&venues=513"
    "&tplFile=luckenbach_list_month&getAllEvents=true"
)
LUCKENBACH_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
}
HONDOS_VENUE = "Hondo's on Main"
HONDOS_AREA = "Fredericksburg"
HONDOS_CALENDAR = "https://www.hondosonmain.com/livemusic"
HONDOS_COLLECTION = "51f2987ee4b0426c72347b75"
HONDOS_FEED = "https://www.hondosonmain.com/api/open/GetItemsByMonth"
CROSSROADS_VENUE = "Crossroads Saloon"
CROSSROADS_AREA = "Fredericksburg"
CROSSROADS_CALENDAR = "https://crossroads-texas.com/calendar"
CROSSROADS_FEED = "https://rails-admin.spillover.com/esites-api/v1/crossroads-texas/calendar_events"
ROCKBOX_VENUE = "Rockbox Theater"
ROCKBOX_AREA = "Fredericksburg"
ROCKBOX_CALENDAR = "https://www.rockboxtheater.com/"
ALTSTADT_VENUE = "Altstadt Brewery"
ALTSTADT_AREA = "Fredericksburg"
ALTSTADT_CALENDAR = "https://altstadtbeer.com/happenings"
ALTSTADT_REST = "https://altstadtbeer.com/wp-json/tribe/events/v1/events"
ALTSTADT_CFG = {
    "venue": ALTSTADT_VENUE,
    "area": ALTSTADT_AREA,
    "category": "Music",
    "url": ALTSTADT_CALENDAR,
    "rest_url": ALTSTADT_REST,
    "exclude": ["closed", "private"],
}
HILLTOP_VENUE = "Hill Top Cafe"
HILLTOP_AREA = "Fredericksburg"
HILLTOP_CALENDAR = "https://www.hilltopcafe.com/events"
ALBERT_VENUE = "Albert Dance Hall"
ALBERT_AREA = "Albert · near Fredericksburg"
JOSABIS_VENUE = "Josabi's"
JOSABIS_AREA = "Helotes"
JOSABIS_URL = "https://www.josabis.com/"
JOSABIS_LIVE_URL = "https://www.josabis.com/live-music-events"
JOSABIS_SEED_PATH = BASE / "data" / "josabis_2027.json"
MARKET_CLOSURES_PATH = BASE / "data" / "market_closures.json"
CIBOLO_VENUE = "Cibolo Farmers Market at Herff Farm"
CIBOLO_AREA = "Boerne"
CIBOLO_TIME = "9am–1pm"
CIBOLO_WEBSITE = "https://www.cibolo.org/farmers-market"
CIBOLO_SERIES_ICAL = "https://theboernelife.com/events/summary/?related_series=80825&ical=1"
CIBOLO_SERIES_HTML = "https://theboernelife.com/series/farmers-market-at-herff-farm/"
CIBOLO_VENUE_ICAL = "https://theboernelife.com/venue/herff-farm/?ical=1"
CIBOLO_VENUE_HTML = "https://theboernelife.com/venue/herff-farm/"
CIBOLO_TITLE_RE = re.compile(
    r"\b(?:cibolo\s+farmers\s+market(?:\s+at\s+herff(?:\s+farm)?)?|"
    r"farmers\s+market\s+at\s+herff(?:\s+farm)?)\b",
    re.I,
)
CIBOLO_SKIP_RE = re.compile(
    r"\b(?:storytime|story\s+time|garden\s+tour|harvest\s+day|butterfly\s+day)\b",
    re.I,
)
BOERNE_FM_VENUE = "Boerne Farmers Market"
BOERNE_FM_AREA = "Boerne"
BOERNE_FM_TIME = "4pm–7pm"
BOERNE_FM_WEBSITE = "https://www.boernefm.com"
BOERNE_FM_ADDRESS = "157 S Main St, Boerne, TX 78006"
BOERNE_FM_ICAL = "https://theboernelife.com/venue/boerne-farmers-market/?ical=1"
BOERNE_FM_HTML = "https://theboernelife.com/venue/boerne-farmers-market/"
BOERNE_FM_TITLE_RE = re.compile(r"\bboerne\s+farmers['’]?\s+market\b", re.I)
BOERNE_FM_STALE_ADDRESS_RE = re.compile(
    r"\b(?:100\s+N(?:orth)?\s+Main|402\s+E(?:ast)?\s+Blanco)\b",
    re.I,
)
MARKET_SCHEDULES_PATH = BASE / "data" / "market_schedules.json"
GRUENE_MD_VENUE = "Gruene Market Days"
GRUENE_MD_AREA = "Gruene"
GRUENE_MD_URL = "https://gruenetexas.com/market-days"
GRUENE_MD_URL_WWW = "https://www.gruenetexas.com/market-days/"
FBG_TD_VENUE = "Fredericksburg Trade Days"
FBG_TD_AREA = "Fredericksburg"
FBG_TD_URL = "https://fbgtradedays.com"
NB_FM_VENUE = "New Braunfels Farmers Market"
NB_FM_AREA = "New Braunfels"
NB_FM_URL = "https://nbfarmersmarket.com"
NB_FM_EVENTS_URL = "https://nbfarmersmarket.com/events-2"
HELOTES_MP_VENUE = "Helotes MarketPlace"
HELOTES_MP_AREA = "Helotes"
HELOTES_MP_URL = "https://helotesmarketplace.com/schedule"
BANDERA_MD_VENUE = "Bandera Market Days"
BANDERA_MD_AREA = "Bandera"
BANDERA_MD_URL = "https://banderabusiness.com/2026-market-days"
MONTH_NAME_TO_NUM = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}
JOSABIS_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}
JOSABIS_DATE_RE = re.compile(
    r"\b(?:MON(?:DAY)?|TUE(?:S(?:DAY)?)?|WED(?:NESDAY)?|THU(?:RS(?:DAY)?)?|"
    r"FRI(?:DAY)?|SAT(?:URDAY)?|SUN(?:DAY)?)\s+"
    r"(JAN(?:UARY)?|FEB(?:RUARY)?|MAR(?:CH)?|APR(?:IL)?|MAY|JUNE?|JULY?|"
    r"AUG(?:UST)?|SEP(?:T(?:EMBER)?)?|OCT(?:OBER)?|NOV(?:EMBER)?|DEC(?:EMBER)?)"
    r"\s+(\d{1,2})"
    r"(?:\s*(?:AT|[-\u2013\u2014])\s*(\d{1,2})(?::(\d{2}))?\s*(AM|PM))?",
    re.I,
)
JOSABIS_COMMUNITY_RE = re.compile(
    r"\b(?:comedy|bingo|old\s+town|community)\b",
    re.I,
)

ALBERT_CALENDAR = "https://alberttexas.com/pages/live-music"
BARONS_VENUE = "The Club at Barons CreekSide"
BARONS_AREA = "Fredericksburg"
BARONS_CALENDAR = "https://www.baronscreekside.com/the-club.html"
# The Club page prints two music windows (6:15-9:15 and 6:30-9:30) without
# tying either range to a date. Dated lines keep a time when one is present;
# otherwise listings use 6:30 PM, the window printed directly above the lineup.
BARONS_DEFAULT_TIME = "6:30pm"
DOBBS_VENUE = "Salvador DOBBS"
DOBBS_AREA = "Boerne"
DOBBS_LIVE_PAGE = "https://theboernelife.com/live-music-boerne/"
DOBBS_VENUE_PAGE = "https://theboernelife.com/venue/salvador-dobbs/"
DOBBS_ICAL = "https://theboernelife.com/venue/salvador-dobbs/?ical=1"
DOBBS_MUSIC_ICAL = (
    "https://theboernelife.com/?post_type=tribe_events&ical=1"
    "&eventDisplay=list&tribe_events_cat=music"
)
DOBBS_REST = "https://theboernelife.com/wp-json/tribe/events/v1/events/"
DOBBS_TRIBE_VENUE_ID = "2257"
DOBBS_VENUE_RE = re.compile(r"salvador\s+dobbs|\bdobbs\b", re.I)
DOBBS_FILLER_RE = re.compile(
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
    | \btaco\s+tuesday\b
    | \bpizza\s+night\b
    | \b(?:boneless\s+)?wings?\s+(?:night|wednesday|specials?)\b
    | \bboneless\s+wings\b
    | \bcrawfish\b
    | \bbrunch\b
    | \bhappy\s+hour\b
    | \bburger\s+night\b
    | \b(?:food|drink|dinner)\s+specials?\b
    | \bprivate\b
    | \bclosed\b
    | \brental\b
    """,
    re.I | re.VERBOSE,
)
BARONS_WEEKDAYS = {
    "mon": 0, "monday": 0, "tue": 1, "tues": 1, "tuesday": 1,
    "wed": 2, "wednesday": 2, "thu": 3, "thur": 3, "thurs": 3, "thursday": 3,
    "fri": 4, "friday": 4, "sat": 5, "saturday": 5, "sun": 6, "sunday": 6,
}
POLITE_FETCH_ATTEMPTS = 3
ALBERT_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}

TRACKED_VENUES = [
    "Gruene Hall", "Brauntex Theatre", "The Pearl", "The Bevy Hotel",
    "The Dodging Duck Brewhaus",
    "Singing Water Vineyards", "Cocky Rooster Bar", "8th Street Market",
    "Bending Branch Winery", "John T. Floore's Country Store", "Josabi's",
    "Sam's Burger Joint", "Free Roam Brewing Company", "Shopping with Siobhain",
    "Whitewater Amphitheater", "Tapatio Springs Resort", "Krause's Cafe",
    "Cave Without a Name", "Boerne Market Days",
    "Cibolo Farmers Market at Herff Farm", "Boerne Farmers Market",
    "Gruene Market Days", "New Braunfels Farmers Market",
    "Fredericksburg Trade Days", "Helotes MarketPlace", "Bandera Market Days",
    "11th Street Cowboy Bar", "Flying L Ranch Resort — Wild West Bar & Grill",
    "Arkey Blue's Silver Dollar", "The Longhorn at Way Back Texas",
    "First National Ice Haus", "Wildhorse Saloon",
    "Luckenbach Texas", "Hondo's on Main", "Crossroads Saloon",
    "Rockbox Theater", "Altstadt Brewery", "Hill Top Cafe",
    "Albert Dance Hall", "The Club at Barons CreekSide", "Salvador DOBBS",
]


def log(*a):
    print("[scraper]", *a, file=sys.stderr)


def now_ct():
    return dt.datetime.now(CT)


def today_ct():
    return now_ct().date()


def unescape(s):
    return htmlmod.unescape(re.sub(r"\s+", " ", str(s or "")).strip())


def looks_like_challenge(status_code, text):
    low = (text or "")[:4000].lower()
    if status_code in (202, 403, 429, 503):
        return True
    markers = (
        "just a moment",
        "one moment, please",
        "please wait while your request is being verified",
        "cf-browser-verification",
        "challenge-platform",
        "sgcaptcha",
        "/.well-known/sgcaptcha/",
        "attention required",
        "enable javascript and cookies",
    )
    return any(m in low for m in markers)


def fetch_response(url, ua=None, accept=None, timeout=30):
    import requests
    headers = {
        "User-Agent": ua or UA_CHROME,
        "Accept": accept or "text/html,application/xhtml+xml,application/xml;q=0.9,application/json,text/calendar,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Connection": "close",
    }
    last_error = None
    last_response = None
    ua_cycle = [headers["User-Agent"], UA_HCB, UA_BOT, UA_CHROME]
    seen = []
    for candidate in ua_cycle:
        if candidate not in seen:
            seen.append(candidate)
    for attempt, candidate in enumerate(seen):
        headers["User-Agent"] = candidate
        try:
            r = requests.get(url, timeout=timeout, headers=headers)
            last_response = r
            if looks_like_challenge(r.status_code, r.text) and attempt < len(seen) - 1:
                continue
            return r
        except Exception as e:
            last_error = e
            if attempt == len(seen) - 1:
                break
    if last_response is not None:
        return last_response
    raise last_error


def fetch_polite(url, ua=None, accept=None, timeout=30, attempts=POLITE_FETCH_ATTEMPTS):
    """Fetch with one polite UA and a small retry cap. Never cycles browser UAs."""
    import requests
    headers = {
        "User-Agent": ua or UA_HCB,
        "Accept": accept or "text/html,application/xhtml+xml,application/xml;q=0.9,application/json,text/calendar,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Connection": "close",
    }
    last_error = None
    last_response = None
    tries = max(1, min(int(attempts or 1), POLITE_FETCH_ATTEMPTS))
    for _attempt in range(tries):
        try:
            response = requests.get(url, timeout=timeout, headers=headers)
            last_response = response
            if looks_like_challenge(response.status_code, response.text):
                last_error = RuntimeError(
                    "blocked by bot challenge (%s) for %s" % (response.status_code, url)
                )
                continue
            if response.status_code >= 400:
                last_error = RuntimeError("HTTP %s for %s" % (response.status_code, url))
                continue
            return response
        except Exception as e:
            last_error = e
    if last_response is not None and last_error is None:
        return last_response
    raise last_error or RuntimeError("fetch failed for %s" % url)


def fetch(url, ua=None, accept=None, timeout=30):
    r = fetch_response(url, ua=ua, accept=accept, timeout=timeout)
    if looks_like_challenge(r.status_code, r.text):
        raise RuntimeError("blocked by bot challenge (%s) for %s" % (r.status_code, url))
    r.raise_for_status()
    return r


def fetch_text(url, **kw):
    return fetch(url, **kw).text


def fetch_impersonated(url, accept=None, timeout=30):
    """Fetch Cloudflare-protected pages with a browser TLS fingerprint.

    Plain requests from cloud/Render IPs get a 403 challenge on gruenehall.com.
    curl_cffi impersonation is enough; no headless browser is required.
    """
    try:
        from curl_cffi import requests as crequests
    except ImportError as e:
        raise RuntimeError("curl_cffi is required to fetch Cloudflare-protected calendars") from e
    headers = {
        "Accept": accept or "text/html,application/xhtml+xml,application/xml;q=0.9,application/json,text/calendar,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    last_error = None
    last_response = None
    for impersonate in GRUENE_IMPERSONATE:
        try:
            r = crequests.get(url, impersonate=impersonate, timeout=timeout, headers=headers)
            last_response = r
            if looks_like_challenge(r.status_code, r.text):
                continue
            if r.status_code >= 400:
                continue
            return r
        except Exception as e:
            last_error = e
    if last_response is not None:
        if looks_like_challenge(last_response.status_code, last_response.text):
            raise RuntimeError(
                "blocked by bot challenge (%s) for %s" % (last_response.status_code, url)
            )
        last_response.raise_for_status()
        return last_response
    raise last_error


def to_ct(value):
    if value is None:
        return None
    if isinstance(value, dt.datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=CT)
        return value.astimezone(CT)
    if isinstance(value, dt.date):
        return dt.datetime(value.year, value.month, value.day, tzinfo=CT)
    return None


def parse_ical(text):
    from icalendar import Calendar
    if "BEGIN:VCALENDAR" not in text:
        raise RuntimeError("response is not an iCalendar feed")
    cal = Calendar.from_ical(text)
    out = []
    for comp in cal.walk("VEVENT"):
        raw = comp.get("DTSTART")
        if raw is None:
            continue
        d = raw.dt
        start = to_ct(d if isinstance(d, dt.datetime) else dt.datetime(d.year, d.month, d.day))
        cats = comp.get("CATEGORIES")
        catlist = []
        if cats is not None:
            try:
                catlist = [str(c) for c in cats.cats]
            except Exception:
                catlist = [str(cats)]
        url = comp.get("URL")
        out.append({
            "summary": unescape(comp.get("SUMMARY", "")),
            "start": start,
            "all_day": not isinstance(d, dt.datetime),
            "categories": catlist,
            "location": unescape(comp.get("LOCATION", "")),
            "url": str(url) if url else "",
        })
    return out


def fmt_time(ev):
    if ev.get("all_day"):
        return "All day"
    start = ev["start"]
    return start.strftime("%-I:%M%p").lower().replace(":00", "")


def price_from(ev):
    cats = " ".join(ev.get("categories") or []).lower()
    if "free" in cats:
        return "Free"
    if "ticketed" in cats:
        return "Ticketed"
    return ""


def keep(ev, cfg):
    s = ev["summary"].lower()
    loc = ev.get("location", "").lower()
    for x in cfg.get("exclude", []):
        if x in s:
            return False
    inc = cfg.get("include")
    inc_loc = cfg.get("include_loc")
    if inc or inc_loc:
        ok = False
        if inc and any(x in s for x in inc):
            ok = True
        if inc_loc and any(x in loc for x in inc_loc):
            ok = True
        if not ok:
            return False
    return True


def event_row(date, venue, area, category, act, time, ticket, source, price=""):
    return {
        "date": date,
        "venue": venue,
        "area": area,
        "category": category,
        "act": unescape(act),
        "time": time or "",
        "ticket": ticket or source,
        "source": source,
        "price": price or "",
    }


def _html_fallback_rows(cfg):
    html_url = cfg.get("html_fallback")
    if not html_url:
        return None
    html = fetch_text(html_url, ua=cfg.get("ua"))
    rows = parse_boernelife_jsonld(html, cfg)
    if rows or "0 events found" in html.lower() or "no results found" in html.lower():
        return rows
    # Gruene Hall and similar archive pages: accept JSON-LD events when present.
    if rows:
        return rows
    return None


def _category_for(cfg, summary, location=""):
    cat = cfg["category"]
    if cfg["venue"] == "Brauntex Theatre":
        s = summary.lower()
        cat = "Music" if any(h in s for h in MUSIC_HINTS) and "cinema" not in s else "Theater/Arts"
    if cfg["venue"] == "The Pearl":
        cat = "Music" if "stable hall" in (location or "").lower() else "Festival/Market"
    if cfg.get("retag_market") and any(h in summary.lower() for h in cfg["retag_market"]):
        cat = "Festival/Market"
    return cat


def rows_from_ical_events(cfg, raw):
    rows = []
    source = cfg["url"].split("?")[0]
    for ev in raw:
        if not ev["summary"] or not keep(ev, cfg):
            continue
        cat = _category_for(cfg, ev["summary"], ev.get("location", ""))
        price = price_from(ev)
        if cfg["venue"] == "Krause's Cafe" and not price:
            price = "Free"
        rows.append(event_row(
            ev["start"].strftime("%Y-%m-%d"), cfg["venue"], cfg["area"], cat,
            ev["summary"], fmt_time(ev), ev["url"] or source, source, price,
        ))
    return rows


def parse_tribe_rest(payload, cfg, today=None):
    today = today or today_ct()
    if isinstance(payload, str):
        payload = json.loads(payload)
    events = payload.get("events") if isinstance(payload, dict) else payload
    if not isinstance(events, list):
        raise RuntimeError("Tribe REST payload missing events")
    rows = []
    source = (cfg.get("url") or "").split("?")[0] or cfg.get("rest_url", "")
    for item in events:
        if not isinstance(item, dict):
            continue
        name = unescape(item.get("title") or "")
        if not name:
            continue
        venue_info = item.get("venue") or {}
        location = ""
        if isinstance(venue_info, dict):
            location = unescape(venue_info.get("venue") or venue_info.get("address") or "")
        fake = {"summary": name, "location": location, "categories": []}
        cats = item.get("categories") or []
        cat_names = []
        for c in cats:
            if isinstance(c, dict):
                cat_names.append(str(c.get("name") or ""))
            else:
                cat_names.append(str(c))
        fake["categories"] = cat_names
        if not keep(fake, cfg):
            continue
        start_s = item.get("start_date") or ""
        try:
            start = to_ct(dt.datetime.fromisoformat(start_s.replace(" ", "T")))
        except Exception:
            continue
        if start.date() < today - dt.timedelta(days=1):
            continue
        cat = _category_for(cfg, name, location)
        time = "All day" if item.get("all_day") else start.strftime("%-I:%M%p").lower().replace(":00", "")
        cost = unescape(item.get("cost") or "")
        price = ""
        if cost:
            price = "Free" if cost.lower() in ("free", "$0", "$0.00", "0") else cost
        elif any("free" in c.lower() for c in cat_names):
            price = "Free"
        elif any("ticket" in c.lower() for c in cat_names):
            price = "Ticketed"
        if cfg["venue"] == "Krause's Cafe" and not price:
            price = "Free"
        url = item.get("website") or item.get("url") or source
        rows.append(event_row(
            start.strftime("%Y-%m-%d"), cfg["venue"], cfg["area"], cat,
            name, time, url, source, price,
        ))
    return rows


def scrape_tribe_rest(cfg, getter=None, today=None):
    rest = cfg.get("rest_url")
    if not rest:
        raise RuntimeError("no Tribe REST endpoint configured")
    today = today or today_ct()
    end = today + dt.timedelta(days=HORIZON_DAYS)
    url = "%s?per_page=50&start_date=%s&end_date=%s" % (rest, today.isoformat(), end.isoformat())
    getter = getter or (lambda u, **kw: fetch(u, ua=cfg.get("ua") or UA_HCB, **kw))
    rows = []
    pages = 0
    while url and pages < 8:
        r = getter(url, accept="application/json,*/*")
        payload = r.json()
        rows.extend(parse_tribe_rest(payload, cfg, today=today))
        url = payload.get("next_rest_url") if isinstance(payload, dict) else None
        pages += 1
    return rows


def scrape_ical_venue(cfg, text=None):
    raw_text = None
    fetch_error = None
    if text is not None:
        raw_text = text
    else:
        try:
            r = fetch_response(cfg["url"], ua=cfg.get("ua") or UA_HCB, accept="text/calendar,text/html,*/*")
            raw_text = r.text
            if looks_like_challenge(r.status_code, raw_text) or "BEGIN:VCALENDAR" not in raw_text:
                fetch_error = RuntimeError("iCal endpoint returned HTML")
                raw_text = None
        except Exception as e:
            fetch_error = e
    if raw_text is not None and "BEGIN:VCALENDAR" in raw_text:
        return rows_from_ical_events(cfg, parse_ical(raw_text))
    rest_error = None
    if cfg.get("rest_url") and text is None:
        try:
            rows = scrape_tribe_rest(cfg)
            if rows:
                return rows
        except Exception as e:
            rest_error = e
    rows = _html_fallback_rows(cfg)
    if rows is not None:
        return rows
    if rest_error:
        raise rest_error
    if fetch_error:
        raise fetch_error
    raise RuntimeError("iCal endpoint returned HTML")


def parse_boernelife_jsonld(html, cfg):
    rows = []
    source = cfg.get("html_fallback") or cfg["url"].split("?")[0]
    for block in re.findall(r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>([\s\S]*?)</script>', html, re.I):
        try:
            data = json.loads(block)
        except Exception:
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            types = item.get("@type")
            type_l = " ".join(types) if isinstance(types, list) else str(types or "")
            if "Event" not in type_l:
                continue
            name = unescape(item.get("name", ""))
            if not name:
                continue
            fake = {"summary": name, "location": "", "categories": []}
            if not keep(fake, cfg):
                continue
            start_s = item.get("startDate") or ""
            try:
                start = to_ct(dt.datetime.fromisoformat(start_s.replace("Z", "+00:00")))
            except Exception:
                continue
            cat = cfg["category"]
            if cfg.get("retag_market") and any(h in name.lower() for h in cfg["retag_market"]):
                cat = "Festival/Market"
            time = "All day" if "T" not in start_s else start.strftime("%-I:%M%p").lower().replace(":00", "")
            price = "Free" if "free" in unescape(item.get("description", "")).lower() else ""
            rows.append(event_row(
                start.strftime("%Y-%m-%d"), cfg["venue"], cfg["area"], cat,
                name, time, item.get("url") or source, source, price,
            ))
    return rows


def _ical_venue_cfg(venue):
    return next(c for c in ICAL_VENUES if c["venue"] == venue)


def _bevy_cfg():
    return _ical_venue_cfg("The Bevy Hotel")


def _duck_cfg():
    return _ical_venue_cfg("The Dodging Duck Brewhaus")


def _timely_venue_name(item):
    tax = item.get("taxonomies") or {}
    names = []
    for venue in tax.get("taxonomy_venue") or []:
        if isinstance(venue, dict):
            names.append(unescape(venue.get("title") or ""))
        else:
            names.append(unescape(venue))
    return " ".join(n for n in names if n)


def _timely_item_slug(item):
    slug = unescape(item.get("custom_url") or "")
    if slug:
        return slug.lower()
    url = unescape(item.get("canonical_url") or item.get("url") or "")
    match = re.search(r"/event/([^/?#]+)", url, re.I)
    return (match.group(1) if match else "").lower()


def _is_bevy_timely_item(item):
    title = unescape(item.get("title") or "")
    venue = _timely_venue_name(item)
    return "bevy" in ("%s %s" % (title, venue)).lower()


def _is_duck_timely_item(item):
    title = unescape(item.get("title") or "")
    venue = _timely_venue_name(item)
    blob = ("%s %s" % (title, venue)).lower()
    slug = _timely_item_slug(item)
    return (
        "dodging duck" in blob
        or "the duck" in blob
        or "live-at-the-duck" in slug
    )


def _apply_default_price(rows, cfg):
    default = (cfg.get("default_price") or "").strip()
    if not default:
        return rows
    for row in rows:
        if not (row.get("price") or "").strip():
            row["price"] = default
    return rows


def parse_timely_visit_boerne(payload, cfg, today=None, matcher=None):
    """Parse Visit Boerne Timely JSON into venue rows using a matcher."""
    today = today or today_ct()
    matcher = matcher or (lambda _item: True)
    if isinstance(payload, str):
        payload = json.loads(payload)
    data = payload.get("data") if isinstance(payload, dict) and "data" in payload else payload
    items = data.get("items") if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise RuntimeError("Timely payload missing items")
    rows = []
    source = VISIT_BOERNE_CALENDAR
    for item in items:
        if not isinstance(item, dict) or not matcher(item):
            continue
        name = unescape(item.get("title") or "")
        if not name:
            continue
        location = _timely_venue_name(item)
        fake = {"summary": name, "location": location, "categories": []}
        if not keep(fake, cfg):
            continue
        start_s = item.get("start_datetime") or ""
        try:
            start = to_ct(dt.datetime.fromisoformat(start_s.replace(" ", "T")))
        except Exception:
            continue
        if start.date() < today:
            continue
        cat = _category_for(cfg, name, location)
        time = "All day" if item.get("allday") else start.strftime("%-I:%M%p").lower().replace(":00", "")
        cost_display = str(item.get("cost_display") or "").strip()
        ticket_type = str(item.get("ticket_type") or "").lower()
        price = ""
        if cost_display.lower() in ("0", "0.0", "0.00", "free") or ticket_type in ("no_ticket", "free"):
            price = "Free"
        elif cost_display:
            price = cost_display
        ticket = item.get("canonical_url") or item.get("url") or source
        rows.append(event_row(
            start.strftime("%Y-%m-%d"), cfg["venue"], cfg["area"], cat,
            name, time, ticket, source, price,
        ))
    return _apply_default_price(rows, cfg)


def parse_timely_bevy(payload, cfg=None, today=None):
    """Parse Visit Boerne Timely JSON into Bevy Hotel rows."""
    return parse_timely_visit_boerne(
        payload, cfg or _bevy_cfg(), today=today, matcher=_is_bevy_timely_item
    )


def parse_timely_duck(payload, cfg=None, today=None):
    """Parse Visit Boerne Timely JSON into Dodging Duck Brewhaus rows."""
    return parse_timely_visit_boerne(
        payload, cfg or _duck_cfg(), today=today, matcher=_is_duck_timely_item
    )


def _timely_headers():
    return {
        "User-Agent": UA_HCB,
        "Accept": "application/json,*/*",
        "X-Api-Key": VISIT_BOERNE_TIMELY_API_KEY,
    }


def fetch_timely(url, timeout=30):
    import requests
    r = requests.get(url, timeout=timeout, headers=_timely_headers())
    if looks_like_challenge(r.status_code, r.text):
        raise RuntimeError("blocked by bot challenge (%s) for %s" % (r.status_code, url))
    r.raise_for_status()
    return r


def scrape_timely_visit_boerne(cfg, matcher, today=None, getter=None):
    today = today or today_ct()
    end = today + dt.timedelta(days=HORIZON_DAYS)
    getter = getter or fetch_timely
    rows = []
    page = 1
    while page <= 12:
        url = (
            "%s?per_page=50&page=%d&start_date=%s&end_date=%s"
            % (VISIT_BOERNE_TIMELY_API, page, today.isoformat(), end.isoformat())
        )
        payload = getter(url).json()
        rows.extend(parse_timely_visit_boerne(payload, cfg, today=today, matcher=matcher))
        data = payload.get("data") if isinstance(payload, dict) else {}
        if not isinstance(data, dict) or not data.get("has_next"):
            break
        page += 1
    # Recurring instances share a title; keep one row per date/time.
    deduped = []
    seen = set()
    for row in rows:
        key = (row["date"], row["time"], row["act"])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(row)
    return deduped


def scrape_bevy_timely(cfg=None, today=None, getter=None):
    cfg = cfg or _bevy_cfg()
    return scrape_timely_visit_boerne(cfg, _is_bevy_timely_item, today=today, getter=getter)


def scrape_duck_timely(cfg=None, today=None, getter=None):
    cfg = cfg or _duck_cfg()
    return scrape_timely_visit_boerne(cfg, _is_duck_timely_item, today=today, getter=getter)


def _scrape_visit_boerne_venue(cfg, timely_fn, scrape_fn, empty_label, today=None, getter=None):
    """Live scrape: Visit Boerne Timely JSON, then The Boerne Life iCal/HTML."""
    errors = []
    timely_ok = False
    venue = cfg["venue"]
    try:
        rows = timely_fn(cfg, today=today, getter=getter)
        timely_ok = True
        if rows:
            log("%s live source timely: %d events" % (venue, len(rows)))
            scrape_fn.last_source = "timely"
            return rows
        errors.append("Visit Boerne Timely returned 0 %s events" % empty_label)
    except Exception as e:
        errors.append("timely: %s" % e)
        log("%s timely failed (%s)" % (venue, e))
    try:
        rows = _apply_default_price(scrape_ical_venue(cfg), cfg)
        scrape_fn.last_source = "boernelife"
        if rows:
            log("%s live source boernelife: %d events" % (venue, len(rows)))
        return rows
    except Exception as e:
        errors.append("boernelife: %s" % e)
        log("%s Boerne Life fallback failed (%s)" % (venue, e))
    scrape_fn.last_source = None
    if timely_ok:
        return []
    raise RuntimeError("%s live sources failed: %s" % (venue, "; ".join(errors)[:280]))


def scrape_bevy(today=None, getter=None):
    """Live Bevy scrape: Visit Boerne Timely JSON, then The Boerne Life iCal/HTML."""
    return _scrape_visit_boerne_venue(
        _bevy_cfg(), scrape_bevy_timely, scrape_bevy, "Bevy", today=today, getter=getter
    )


def scrape_duck(today=None, getter=None):
    """Live Duck scrape: Visit Boerne Timely JSON, then The Boerne Life iCal/HTML."""
    return _scrape_visit_boerne_venue(
        _duck_cfg(), scrape_duck_timely, scrape_duck, "Duck", today=today, getter=getter
    )


scrape_bevy.last_source = None
scrape_duck.last_source = None


def comfort_venue_for(location, summary):
    blob = f"{location} {summary}".lower()
    if any(x in blob for x in COMFORT_SKIP_LOC) or any(x in summary.lower() for x in COMFORT_SKIP_TITLE):
        return None
    if "singing water" in blob:
        return None
    for key, meta in COMFORT_KEEP.items():
        if key in blob:
            return meta
    return None


def parse_comfort_ics(text):
    rows = []
    for ev in parse_ical(text):
        meta = comfort_venue_for(ev["location"], ev["summary"])
        if not meta:
            continue
        venue, area, category = meta
        title = ev["summary"]
        low = title.lower()
        if venue == "Cocky Rooster Bar":
            musicish = any(x in low for x in ["live music", "band", "concert", "nye", "new year", "bash"])
            category = "Music" if musicish else "Festival/Market"
        if venue == "8th Street Market":
            category = "Festival/Market"
        if venue == "Bending Branch Winery" and any(h in title.lower() for h in ["music", "concert", "band"]):
            category = "Music"
        price = "Free" if "free" in title.lower() else ""
        rows.append(event_row(
            ev["start"].strftime("%Y-%m-%d"), venue, area, category,
            title, fmt_time(ev), ev["url"] or COMFORT_ICS, "https://www.comfortchamber.com/events", price,
        ))
    return rows


def scrape_comfort():
    rows = parse_comfort_ics(fetch_text(COMFORT_ICS, accept="text/calendar,text/html,*/*"))
    return [row for row in rows if row.get("venue") != BENDING_BRANCH_VENUE]


def parse_floores(html):
    blocks = re.findall(r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>([\s\S]*?)</script>', html, re.I)
    if not blocks:
        raise RuntimeError("Floore's page missing JSON-LD")
    data = json.loads(blocks[0])
    if isinstance(data, dict):
        data = [data]
    times = re.findall(r'allUpcomingEventsList_\d+_times">([^<]+)', html)
    rows = []
    for i, item in enumerate(data):
        name = unescape(item.get("name", ""))
        if not name:
            continue
        low = name.lower()
        if "reese bros" in low and "bbq" in low:
            continue
        date = (item.get("startDate") or "")[:10]
        if not date:
            continue
        time = unescape(times[i]) if i < len(times) else ""
        price = ""
        offers = item.get("offers") or {}
        try:
            p = float(offers.get("price") or offers.get("lowPrice") or 0)
        except Exception:
            p = 0
        if "dine and dance" in low or p == 0:
            price = "Free"
        elif p:
            price = "Ticketed"
        url = item.get("url") or FLOORES_URL
        if url.startswith("http://"):
            url = "https://" + url[len("http://"):]
        rows.append(event_row(
            date, "John T. Floore's Country Store", "Helotes", "Music",
            name, time, url, FLOORES_URL, price,
        ))
    return rows


def scrape_floores():
    return parse_floores(fetch_text(FLOORES_URL))


def parse_gruene_prekindle(html):
    """Parse Gruene Hall's official Prekindle ticket calendar."""
    blocks = re.findall(r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>([\s\S]*?)</script>', html, re.I)
    if not blocks:
        raise RuntimeError("Gruene Hall Prekindle page missing JSON-LD")
    data = json.loads(blocks[0])
    if isinstance(data, dict):
        data = [data]
    times = re.findall(r'allUpcomingEventsList_\d+_times">([^<]+)', html)
    cfg = next(c for c in ICAL_VENUES if c["venue"] == "Gruene Hall")
    rows = []
    for i, item in enumerate(data):
        name = unescape(item.get("name", ""))
        if not name:
            continue
        fake = {"summary": name, "location": "Gruene Hall", "categories": []}
        if not keep(fake, cfg):
            continue
        date = (item.get("startDate") or "")[:10]
        if not date:
            continue
        time = unescape(times[i]) if i < len(times) else ""
        price = "Ticketed"
        offers = item.get("offers") or {}
        try:
            p = float(offers.get("price") or offers.get("lowPrice") or 0)
        except Exception:
            p = 0
        if p:
            price = "$%g" % p if p != int(p) else "$%d" % int(p)
        url = item.get("url") or GRUENE_PREKINDLE_URL
        if url.startswith("http://"):
            url = "https://" + url[len("http://"):]
        rows.append(event_row(
            date, "Gruene Hall", "Gruene", "Music",
            name, time, url, GRUENE_PREKINDLE_URL, price,
        ))
    return rows


def _gruene_cfg():
    return next(c for c in ICAL_VENUES if c["venue"] == "Gruene Hall")


def scrape_gruene_tribe(today=None):
    cfg = _gruene_cfg()
    rows = scrape_tribe_rest(
        cfg,
        getter=lambda url, **kw: fetch_impersonated(url, accept=kw.get("accept")),
        today=today,
    )
    if not rows:
        raise RuntimeError("Gruene Hall Tribe REST parsed 0 events")
    return rows


def scrape_gruene_ical():
    cfg = _gruene_cfg()
    r = fetch_impersonated(cfg["url"], accept="text/calendar,text/html,*/*")
    if "BEGIN:VCALENDAR" not in (r.text or ""):
        raise RuntimeError("Gruene Hall iCal endpoint returned HTML")
    rows = rows_from_ical_events(cfg, parse_ical(r.text))
    if not rows:
        raise RuntimeError("Gruene Hall iCal parsed 0 events")
    return rows


def scrape_gruene_html():
    cfg = _gruene_cfg()
    html = fetch_impersonated(cfg["html_fallback"]).text
    rows = parse_boernelife_jsonld(html, cfg)
    today = today_ct().isoformat()
    rows = [r for r in rows if r.get("date", "") >= today]
    if not rows:
        raise RuntimeError("Gruene Hall HTML calendar parsed 0 upcoming events")
    return rows


def scrape_gruene_prekindle():
    rows = parse_gruene_prekindle(fetch_text(GRUENE_PREKINDLE_URL))
    if not rows:
        raise RuntimeError("Gruene Hall Prekindle calendar parsed 0 events")
    return rows


def scrape_gruene_hall():
    """Live Gruene Hall scrape: official Tribe/iCal/HTML, then Prekindle tickets."""
    errors = []
    sources = (
        ("tribe-rest", scrape_gruene_tribe),
        ("ical", scrape_gruene_ical),
        ("html", scrape_gruene_html),
        ("prekindle", scrape_gruene_prekindle),
    )
    for label, fn in sources:
        try:
            rows = fn() or []
            if rows:
                log("Gruene Hall live source %s: %d events" % (label, len(rows)))
                scrape_gruene_hall.last_source = label
                return rows
            errors.append("%s returned 0 events" % label)
        except Exception as e:
            errors.append("%s: %s" % (label, e))
            log("Gruene Hall %s failed (%s)" % (label, e))
    scrape_gruene_hall.last_source = None
    raise RuntimeError("Gruene Hall live sources failed: %s" % "; ".join(errors)[:280])


scrape_gruene_hall.last_source = None


def _month_day_to_date(label, today):
    # "Sun Dec 27" or "Sun Dec 27, 2026"
    m = re.search(r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+(\d{1,2})(?:,\s*(\d{4}))?", label, re.I)
    if not m:
        return None
    months = {n: i for i, n in enumerate(["jan","feb","mar","apr","may","jun","jul","aug","sep","oct","nov","dec"], 1)}
    month = months[m.group(1)[:3].lower()]
    day = int(m.group(2))
    year = int(m.group(3)) if m.group(3) else today.year
    try:
        d = dt.date(year, month, day)
    except ValueError:
        return None
    if not m.group(3) and d < today - dt.timedelta(days=14):
        d = dt.date(year + 1, month, day)
    return d


def parse_sams(payload, today=None):
    today = today or today_ct()
    if isinstance(payload, str):
        payload = json.loads(payload)
    if not payload:
        raise RuntimeError("Sam's WP REST returned no calendar page")
    html = payload[0]["content"]["rendered"]
    cards = re.split(r'seetickets-list-event-container', html)[1:]
    rows = []
    seen = set()
    for card in cards:
        title_m = re.search(r'class="fs-18 bold mb-12 title"><a href="([^"]+)"[^>]*>([^<]+)</a>', card)
        date_m = re.search(r'class="fs-18 bold mt-1r date">([^<]+)', card)
        if not title_m or not date_m:
            continue
        url, title = title_m.group(1), unescape(title_m.group(2))
        day = _month_day_to_date(unescape(date_m.group(1)), today)
        if not day:
            continue
        door = re.search(r'class="see-doortime[^"]*">([^<]+)', card)
        show = re.search(r'class="see-showtime[^"]*">([^<]+)', card)
        bits = []
        if door:
            bits.append("Doors " + unescape(door.group(1)).lower().replace(" ", ""))
        if show:
            bits.append(unescape(show.group(1)).lower().replace(" ", ""))
        time = " / ".join(bits)
        price_m = re.search(r'class="price">([^<]+)', card)
        price = unescape(price_m.group(1)) if price_m else "Ticketed"
        if price.startswith("$0"):
            price = "Free"
        key = (day.isoformat(), title.lower(), url)
        if key in seen:
            continue
        seen.add(key)
        rows.append(event_row(
            day.isoformat(), "Sam's Burger Joint", "San Antonio – near Pearl", "Music",
            title, time, url, "https://samsburgerjoint.com/calendar/", price,
        ))
    if not rows:
        raise RuntimeError("Sam's calendar HTML parsed 0 events")
    return rows


def scrape_sams():
    r = fetch(SAMS_URL, accept="application/json,*/*")
    return parse_sams(r.json())


def parse_freeroam(html):
    rows = []
    seen = set()
    cards = re.findall(
        r'class="card-date">([^<]+)</div>.*?class="card-time">([^<]+)</div>.*?class="text-block-4">([^<]+)</div>.*?href="(/events/[^"]+)"',
        html, re.S,
    )
    for date_s, time_s, title, href in cards:
        link = urljoin(FREEROAM_URL, href)
        if link in seen:
            continue
        seen.add(link)
        try:
            day = dt.datetime.strptime(unescape(date_s), "%B %d, %Y").date()
        except ValueError:
            continue
        rows.append(event_row(
            day.isoformat(), "Free Roam Brewing Company", "Boerne", "Music",
            unescape(title), unescape(time_s).lower().replace(" ", ""),
            link, FREEROAM_URL, "Free",
        ))
    return rows


def scrape_freeroam():
    rows = parse_freeroam(fetch_text(FREEROAM_URL))
    if not rows:
        raise RuntimeError("Free Roam events page parsed 0 events")
    return rows


def parse_siobhain(html):
    # Prefer the structured date field; description text can carry a stale date.
    parts = re.split(r'data-aid="CALENDAR_EVENT_DATE"', html)[1:]
    rows = []
    seen = set()
    for part in parts:
        date_m = re.search(r">(\d{1,2}/\d{1,2}/\d{4})<", part)
        title_m = re.search(r'data-aid="CALENDAR_EVENT_TITLE"[^>]*>([^<]+)<', part)
        if not date_m or not title_m:
            continue
        month, day, year = [int(x) for x in date_m.group(1).split("/")]
        date = dt.date(year, month, day).isoformat()
        title = unescape(title_m.group(1))
        time = ""
        tm = re.search(r'data-aid="CALENDAR_EVENT_TIME"[^>]*>([\s\S]*?)</div>\s*</div>', part)
        if tm:
            time = unescape(re.sub(r"<[^>]+>", " ", tm.group(1))).replace(" - ", "–")
        key = (date, title.lower())
        if key in seen:
            continue
        seen.add(key)
        cat = "Festival/Market" if any(x in title.lower() for x in ["social", "loteria", "lunch", "market"]) else "Music"
        rows.append(event_row(
            date, "Shopping with Siobhain", "Comfort", cat,
            title, time, SIOBHAIN_URL, SIOBHAIN_URL, "",
        ))
    return rows


def scrape_siobhain():
    rows = parse_siobhain(fetch_text(SIOBHAIN_URL))
    if not rows:
        raise RuntimeError("Siobhain events page parsed 0 events")
    return rows


def parse_whitewater(html):
    if re.search(r"there are no upcoming events", html, re.I):
        return []
    rows = []
    seen = set()
    items = re.split(r'class="[^"]*w-dyn-item"', html)[1:]
    for item in items:
        href_m = re.search(r'href="(/event/[^"]+)"', item)
        title_m = re.search(r'class="heading-2">([^<]+)', item)
        date_m = re.search(r'class="text-size-large">([^<]+)', item)
        if not href_m or not title_m or not date_m:
            continue
        link = urljoin(WHITEWATER_URL, href_m.group(1))
        if link in seen:
            continue
        seen.add(link)
        try:
            day = dt.datetime.strptime(unescape(date_m.group(1)), "%B %d, %Y").date()
        except ValueError:
            continue
        sold = re.search(r'alt="Sold Out Show"[^>]*class="([^"]*)"', item)
        price = "Sold out" if sold and "w-condition-invisible" not in sold.group(1) else "Ticketed"
        rows.append(event_row(
            day.isoformat(), "Whitewater Amphitheater", "New Braunfels", "Music",
            unescape(title_m.group(1)), "", link, WHITEWATER_URL, price,
        ))
    return rows


def scrape_whitewater():
    return parse_whitewater(fetch_text(WHITEWATER_URL))


class _TapatioLooksDown(RuntimeError):
    pass


def parse_tapatio(html, status_code=200):
    low = html.lower()
    if status_code >= 400 or "temporarily unavailable" in low or "we'll be right back" in low or "just a moment" in low:
        raise _TapatioLooksDown("Tapatio Springs site unavailable (%s)" % status_code)
    rows = []
    # Best-effort parse if the club site returns a real listing later.
    for m in re.finditer(
        r'(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2}),\s+(\d{4}).{0,80}?([A-Z][^<]{3,80})',
        html,
    ):
        try:
            day = dt.datetime.strptime("%s %s, %s" % (m.group(1), m.group(2), m.group(3)), "%B %d, %Y").date()
        except ValueError:
            continue
        rows.append(event_row(
            day.isoformat(), "Tapatio Springs Resort", "Boerne", "Music",
            unescape(m.group(4)), "", TAPATIO_URL, TAPATIO_URL, "",
        ))
    return rows


def fetch_resilient(url, accept=None, timeout=30):
    """Fetch a public calendar, retrying with a browser TLS fingerprint on 403."""
    last_error = None
    try:
        response = fetch_response(url, ua=UA_CHROME, accept=accept, timeout=timeout)
        if not looks_like_challenge(response.status_code, response.text) and response.status_code < 400:
            return response
        last_error = RuntimeError("HTTP %s for %s" % (response.status_code, url))
    except Exception as e:
        last_error = e
    try:
        return fetch_impersonated(url, accept=accept, timeout=timeout)
    except Exception as e:
        if last_error:
            raise RuntimeError("fetch failed (%s); impersonation also failed (%s)" % (last_error, e)) from e
        raise


def _tapatio_music_item(item):
    title = unescape(item.get("title") or "")
    cats = []
    for cat in item.get("categories") or []:
        cats.append(unescape(cat.get("name") if isinstance(cat, dict) else cat))
    blob = " ".join([title] + cats).lower()
    if any(skip in blob for skip in TAPATIO_CFG["exclude"]):
        return False
    return "music" in blob or "singer" in blob or "songwriter" in blob or "live music" in blob


def parse_tapatio_tribe(payload, today=None):
    today = today or today_ct()
    if isinstance(payload, str):
        payload = json.loads(payload)
    events = payload.get("events") if isinstance(payload, dict) else payload
    if not isinstance(events, list):
        raise RuntimeError("Tapatio Tribe REST payload missing events")
    rows = []
    for item in events:
        if not isinstance(item, dict) or not _tapatio_music_item(item):
            continue
        name = unescape(item.get("title") or "")
        start_s = item.get("start_date") or ""
        try:
            start = to_ct(dt.datetime.fromisoformat(start_s.replace(" ", "T")))
        except Exception:
            continue
        if start.date() < today:
            continue
        time = "All day" if item.get("all_day") else start.strftime("%-I:%M%p").lower().replace(":00", "")
        cost = unescape(item.get("cost") or "")
        price = cost if cost else ""
        rows.append(event_row(
            start.strftime("%Y-%m-%d"), "Tapatio Springs Resort", "Boerne", "Music",
            name, time, item.get("url") or TAPATIO_URL, TAPATIO_URL, price,
        ))
    return rows


def scrape_tapatio(today=None, getter=None):
    """Pull dated Tapatio music nights from the official Tribe calendar."""
    today = today or today_ct()
    end = today + dt.timedelta(days=HORIZON_DAYS)
    getter = getter or (lambda url, **kw: fetch_resilient(url, accept=kw.get("accept")))
    url = "%s?per_page=50&start_date=%s&end_date=%s&categories=music" % (
        TAPATIO_REST, today.isoformat(), end.isoformat(),
    )
    rows = []
    pages = 0
    while url and pages < 4:
        response = getter(url, accept="application/json,*/*")
        payload = response.json() if hasattr(response, "json") else json.loads(response)
        rows.extend(parse_tapatio_tribe(payload, today=today))
        url = payload.get("next_rest_url") if isinstance(payload, dict) else None
        pages += 1
    if rows:
        return rows
    # Category iCal is a fallback when REST is empty; keep only Music-category titles.
    try:
        ical = getter(TAPATIO_MUSIC_ICAL, accept="text/calendar,*/*")
        text = ical.text if hasattr(ical, "text") else str(ical)
        if "BEGIN:VCALENDAR" in text:
            cfg = dict(TAPATIO_CFG)
            parsed = rows_from_ical_events(cfg, parse_ical(text))
            return [row for row in parsed if row.get("date", "") >= today.isoformat()]
    except Exception:
        pass
    return rows


def parse_bending_branch_events(html, today=None):
    """Parse Bending Branch Duda event cards. Dates must include an explicit year."""
    today = today or today_ct()
    rows = []
    seen = set()
    date_re = re.compile(
        r"(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*,\s+"
        r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+"
        r"(\d{1,2}),\s+(20\d{2})"
        r"(?:\s*\|\s*(\d{1,2}:\d{2}\s*[AP]M)(?:\s*to\s*(\d{1,2}:\d{2}\s*[AP]M))?)?",
        re.I,
    )
    month_num = {
        "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
        "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
    }

    time_re = re.compile(
        r"(\d{1,2}:\d{2}\s*[AP]M)(?:\s*to\s*(\d{1,2}:\d{2}\s*[AP]M))?",
        re.I,
    )

    def add(title, date_text, href=""):
        title = unescape(title)
        if not title or title.lower().startswith("closed"):
            return
        match = date_re.search(date_text or "")
        if not match:
            return
        day = dt.date(int(match.group(3)), month_num[match.group(1).lower()[:3]], int(match.group(2)))
        if day < today:
            return
        time = ""
        time_match = None
        if match.group(4):
            time_match = match
            start_t = match.group(4).lower().replace(" ", "")
            end_t = (match.group(5) or "").lower().replace(" ", "")
        else:
            nearby = time_re.search(date_text or "")
            start_t = nearby.group(1).lower().replace(" ", "") if nearby else ""
            end_t = (nearby.group(2) or "").lower().replace(" ", "") if nearby else ""
            time_match = nearby
        if time_match and start_t:
            time = start_t.replace(":00", "")
            if end_t:
                time = "%s–%s" % (time, end_t.replace(":00", ""))
        category = "Music" if any(h in title.lower() for h in ["music", "concert", "band"]) else "Festival/Market"
        key = (day.isoformat(), title.lower())
        if key in seen:
            return
        seen.add(key)
        rows.append(event_row(
            day.isoformat(), BENDING_BRANCH_VENUE, "Comfort", category,
            title, time, href or BENDING_BRANCH_URL, BENDING_BRANCH_URL, "",
        ))

    for block in re.finditer(
        r'caption-title[^>]*>([^<]+)</h3>[\s\S]{0,500}?caption-text[^>]*>([\s\S]*?)</div>',
        html or "",
        re.I,
    ):
        add(block.group(1), unescape(re.sub(r"<[^>]+>", " ", block.group(2))))
    for block in re.finditer(
        r'href="([^"]+)"[^>]*>([^<]{3,120})</a>[\s\S]{0,240}?'
        r'((?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*,\s+[A-Z][a-z]{2}\s+\d{1,2},\s+20\d{2}'
        r'(?:\s*-\s*(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*,\s+[A-Z][a-z]{2}\s+\d{1,2},\s+20\d{2})?)',
        html or "",
        re.I,
    ):
        nearby = html[max(0, block.start() - 180):block.end() + 40]
        add(block.group(2), unescape(re.sub(r"<[^>]+>", " ", nearby)), urljoin(BENDING_BRANCH_URL, block.group(1)))
    return rows


def scrape_bending_branch(today=None, html=None, ics_text=None):
    today = today or today_ct()
    rows = []
    if html is None:
        html = fetch_text(BENDING_BRANCH_URL, ua=UA_CHROME)
    rows.extend(parse_bending_branch_events(html, today=today))
    try:
        text = ics_text if ics_text is not None else fetch_text(COMFORT_ICS, accept="text/calendar,text/html,*/*")
        for row in parse_comfort_ics(text):
            if row.get("venue") == BENDING_BRANCH_VENUE and row.get("date", "") >= today.isoformat():
                rows.append(row)
    except Exception:
        pass
    return dedupe(rows)


def _pearl_cfg():
    return next(c for c in ICAL_VENUES if c["venue"] == PEARL_VENUE)


def parse_stable_hall_calendar(html, today=None):
    today = today or today_ct()
    rows = []
    seen = set()
    items = re.split(r'class="[^"]*w-dyn-item"', html or "")[1:]
    for item in items:
        title_m = re.search(r'class="event-title-2-0">([^<]+)', item)
        date_m = re.search(
            r'class="day-txt">((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},\s+20\d{2})',
            item,
        )
        if not title_m or not date_m:
            continue
        try:
            day = dt.datetime.strptime(date_m.group(1), "%b %d, %Y").date()
        except ValueError:
            continue
        if day < today:
            continue
        title = unescape(title_m.group(1))
        opener_m = re.search(r'class="opener-2-0[^"]*">([^<]+)', item)
        opener = unescape(opener_m.group(1)) if opener_m else ""
        if opener and opener.lower() not in title.lower():
            title = "%s %s" % (title, opener)
        if "stable hall" not in title.lower():
            title = "%s at Stable Hall" % title
        time = ""
        time_m = re.search(r'class="time-txt space-left">([^<]+)', item)
        if time_m:
            raw = unescape(time_m.group(1)).lower().replace(" ", "")
            time = raw.replace(":00", "")
        href_m = re.search(r'href="(https://tixr.com/e/[^"]+)"', item)
        ticket = href_m.group(1) if href_m else STABLE_HALL_CALENDAR
        sold = "sold out" in item.lower() and "w-condition-invisible" not in (
            re.search(r'class="sold-out([^"]*)"', item).group(1) if re.search(r'class="sold-out([^"]*)"', item) else ""
        )
        price = "Sold out" if sold else "Ticketed"
        key = (day.isoformat(), title.lower())
        if key in seen:
            continue
        seen.add(key)
        rows.append(event_row(
            day.isoformat(), PEARL_VENUE, "San Antonio – Pearl", "Music",
            title, time, ticket, STABLE_HALL_CALENDAR, price,
        ))
    return rows


def scrape_pearl(today=None, getter=None, stable_html=None):
    """Pearl listings: Tribe REST first, then Stable Hall's own calendar."""
    today = today or today_ct()
    cfg = _pearl_cfg()
    getter = getter or (lambda url, **kw: fetch_resilient(url, accept=kw.get("accept")))
    rows = []
    errors = []
    try:
        end = today + dt.timedelta(days=HORIZON_DAYS)
        url = "%s?per_page=50&start_date=%s&end_date=%s" % (PEARL_REST, today.isoformat(), end.isoformat())
        pages = 0
        while url and pages < 6:
            response = getter(url, accept="application/json,*/*")
            payload = response.json() if hasattr(response, "json") else json.loads(response)
            rows.extend(parse_tribe_rest(payload, cfg, today=today))
            url = payload.get("next_rest_url") if isinstance(payload, dict) else None
            pages += 1
    except Exception as e:
        errors.append(str(e))
    try:
        html = stable_html
        if html is None:
            response = getter(STABLE_HALL_CALENDAR, accept="text/html,*/*")
            html = response.text if hasattr(response, "text") else str(response)
        rows.extend(parse_stable_hall_calendar(html, today=today))
    except Exception as e:
        errors.append(str(e))
    rows = [row for row in rows if row.get("date", "") >= today.isoformat()]
    rows = _dedupe_pearl_rows(rows)
    if not rows and errors:
        raise RuntimeError("Pearl calendars failed: %s" % "; ".join(errors)[:280])
    return rows


def _norm_event_act(act):
    text = unescape(act or "").lower()
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    text = re.sub(r"\s+at stable hall$", "", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _dedupe_pearl_rows(rows):
    """Keep one Pearl row per date when Tribe and Stable Hall titles overlap."""
    kept = []
    for row in rows or []:
        key = _norm_event_act(row.get("act"))
        date = row.get("date") or ""
        match = None
        for existing in kept:
            if existing.get("date") != date:
                continue
            other = _norm_event_act(existing.get("act"))
            if key == other or (key and other and (key in other or other in key)):
                match = existing
                break
        if match is None:
            kept.append(row)
            continue
        # Prefer the listing that already has a ticket link or a shorter official title.
        if (not match.get("time") and row.get("time")) or (
            "tixr.com" in (row.get("ticket") or "") and "tixr.com" not in (match.get("ticket") or "")
        ):
            match.update(row)
        elif not match.get("price") and row.get("price"):
            match["price"] = row["price"]
    return kept


BANDERA_DETAIL_LINEUP_RE = re.compile(
    r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|"
    r"Mon|Tue|Wed|Thu|Fri|Sat|Sun)\.?,?\s+"
    r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"\.?\s+(\d{1,2})\s*\|\s*"
    r"(\d{1,2}(?::\d{2})?\s*(?:AM|PM|am|pm))"
    r"\s*[–—-]\s*([^|]+?)"
    r"(?=\s*(?:🎸|📅|📍|🎉|#|$|"
    r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|"
    r"Mon|Tue|Wed|Thu|Fri|Sat|Sun)\.?,?\s+"
    r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)))",
    re.I,
)
BANDERA_LOCATION_ROW_RE = re.compile(
    r'hlnk_name_\d+" class="bold" href="([^"]+)">([^<]+)</a>'
    r'[\s\S]*?<td class="gridViewItemDetailsStyle">([\s\S]*?)</td>',
    re.I,
)
BANDERA_LOCATION_DATE_RE = re.compile(
    r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+(\d{1,2})"
    r"(?:\s*[-–]\s*(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2})?"
    r",\s+(20\d{2})",
    re.I,
)


def parse_visit_bandera_location_listings(html):
    listings = []
    for href, title, details in BANDERA_LOCATION_ROW_RE.findall(html or ""):
        text = unescape(re.sub(r"<[^>]+>", " ", details))
        date_m = BANDERA_LOCATION_DATE_RE.search(text)
        if not date_m:
            continue
        listings.append({
            "url": href,
            "title": unescape(title),
            "details": text,
            "date_text": date_m.group(0),
            "range": "-" in date_m.group(0) or "–" in date_m.group(0),
        })
    return listings


def _bandera_month_num(name):
    key = (name or "").lower()[:3]
    return {
        "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
        "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
    }.get(key)


def parse_bandera_event_detail(html, venue, source_url, today=None, listing_date=None):
    """Pull explicit dated music acts from a Visit Bandera event page."""
    today = today or today_ct()
    text = unescape(re.sub(r"<[^>]+>", " ", html or ""))
    year = None
    year_m = re.search(r"\b(20\d{2})\b", text)
    if year_m:
        year = int(year_m.group(1))
    rows = []
    seen = set()
    for match in BANDERA_DETAIL_LINEUP_RE.finditer(text):
        month = _bandera_month_num(match.group(1))
        day_n = int(match.group(2))
        if not month or not year:
            continue
        try:
            day = dt.date(year, month, day_n)
        except ValueError:
            continue
        if day < today:
            continue
        act = unescape(match.group(4)).strip(" .🎸📅📍🎉")
        act = re.split(r"\s*(?:🎸|📅|📍|🎉|#)", act)[0].strip(" .")
        if not act or len(act) > 80 or _bandera_pdf_is_event_filler(act) or _bandera_pdf_is_label_filler(act):
            continue
        time = match.group(3).lower().replace(" ", "").replace(":00", "")
        key = (day.isoformat(), act.lower())
        if key in seen:
            continue
        seen.add(key)
        rows.append(event_row(
            day.isoformat(), venue, "Bandera", "Music",
            act, time, source_url, source_url, "",
        ))
    if rows:
        return rows
    # Single-night pages often name the band in prose instead of a lineup list.
    music_m = re.search(
        r"live music (?:by|from)\s+(.+?)(?:\s+at\s+(\d{1,2}(?::\d{2})?\s*(?:pm|am))|\.|$)",
        text,
        re.I,
    )
    date_m = re.search(
        r"(January|February|March|April|May|June|July|August|September|October|November|December)"
        r"\s+(\d{1,2})(?:,\s+(20\d{2}))?",
        text,
        re.I,
    )
    day = None
    if listing_date:
        day = listing_date
    elif date_m and (date_m.group(3) or year):
        try:
            day = dt.date(int(date_m.group(3) or year), _bandera_month_num(date_m.group(1)), int(date_m.group(2)))
        except Exception:
            day = None
    if music_m and day and day >= today:
        act = unescape(music_m.group(1)).strip(" .")
        act = re.split(r"\s*(?:🎸|📅|📍|🎉|#|We'll|We will)", act)[0].strip(" .")
        time = ""
        if music_m.group(2):
            time = music_m.group(2).lower().replace(" ", "").replace(":00", "")
        else:
            time_m = re.search(r"(?:started at|start(?:s|ed)? at|at)\s+(\d{1,2}(?::\d{2})?\s*(?:pm|am))", text, re.I)
            if time_m:
                time = time_m.group(1).lower().replace(" ", "").replace(":00", "")
        if act and len(act) <= 80 and not _bandera_pdf_is_event_filler(act):
            rows.append(event_row(
                day.isoformat(), venue, "Bandera", "Music",
                act, time, source_url, source_url, "",
            ))
    return rows


def _pdf_rows_for_venue(venue, today=None, pdf_bytes=None):
    today = today or today_ct()
    if pdf_bytes is None:
        html = fetch_text(VISIT_BANDERA_WEEKLY_URL, ua=UA_CHROME)
        pdf_url = discover_visit_bandera_pdf_url(html)
        pdf_bytes = fetch_bytes(pdf_url)
    rows = parse_visit_bandera_pdf(pdf_bytes, today=today, source_url=VISIT_BANDERA_WEEKLY_URL)
    return [row for row in rows if row.get("venue") == venue and row.get("date", "") >= today.isoformat()]


def scrape_bandera_location_venue(venue, location_url, today=None, location_html=None, detail_getter=None, pdf_bytes=None):
    today = today or today_ct()
    rows = []
    try:
        rows.extend(_pdf_rows_for_venue(venue, today=today, pdf_bytes=pdf_bytes))
    except Exception:
        pass
    html = location_html if location_html is not None else fetch_text(location_url, ua=UA_CHROME)
    listings = parse_visit_bandera_location_listings(html)
    getter = detail_getter or (lambda url: fetch_text(url, ua=UA_CHROME))
    month_num = {
        "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
        "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
    }
    for listing in listings:
        date_m = BANDERA_LOCATION_DATE_RE.search(listing["date_text"])
        listing_date = None
        if date_m and not listing["range"]:
            listing_date = dt.date(int(date_m.group(3)), month_num[date_m.group(1).lower()[:3]], int(date_m.group(2)))
            if listing_date < today:
                continue
        try:
            detail = getter(listing["url"])
        except Exception:
            continue
        rows.extend(parse_bandera_event_detail(
            detail, venue, listing["url"], today=today, listing_date=listing_date,
        ))
    return _dedupe_bandera_rows(rows)


def _dedupe_bandera_rows(rows):
    kept = []
    for row in rows or []:
        key = _norm_event_act(row.get("act"))
        match = None
        for existing in kept:
            if existing.get("date") != row.get("date") or existing.get("venue") != row.get("venue"):
                continue
            other = _norm_event_act(existing.get("act"))
            if key == other or (key and other and (key in other or other in key)):
                match = existing
                break
        if match is None:
            kept.append(row)
            continue
        if not match.get("time") and row.get("time"):
            match["time"] = row["time"]
        if not match.get("price") and row.get("price"):
            match["price"] = row["price"]
    return kept


def scrape_longhorn(today=None, **kwargs):
    return scrape_bandera_location_venue(LONGHORN_VENUE, LONGHORN_LOCATION_URL, today=today, **kwargs)


def scrape_wildhorse(today=None, **kwargs):
    return scrape_bandera_location_venue(WILDHORSE_VENUE, WILDHORSE_LOCATION_URL, today=today, **kwargs)


def load_event_overrides(path=None):
    path = pathlib.Path(path) if path else EVENT_OVERRIDES_PATH
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    if isinstance(payload, dict):
        return payload.get("overrides") or []
    return payload if isinstance(payload, list) else []


def apply_event_overrides(events, overrides=None):
    overrides = load_event_overrides() if overrides is None else overrides
    if not overrides:
        return events
    for event in events:
        for item in overrides:
            if (event.get("date") or "") != (item.get("date") or ""):
                continue
            if (event.get("venue") or "") != (item.get("venue") or ""):
                continue
            if (event.get("act") or "").lower() != (item.get("act") or "").lower():
                continue
            if item.get("time"):
                event["time"] = item["time"]
            if item.get("price"):
                event["price"] = item["price"]
            if item.get("ticket"):
                event["ticket"] = item["ticket"]
    return events


def parse_cave_month(html):
    """Parse Cave Without a Name listings.

    The upcoming-events sidebar carries ISO dates and is more reliable than the
    month grid, which repeats neighboring-month teasers.
    """
    rows = []
    seen = set()
    for ev in re.finditer(
        r'views-row[\s\S]*?<a href="(/content/[^"]+)">([^<]+)</a>[\s\S]*?content="(\d{4}-\d{2}-\d{2})[^"]*"[\s\S]*?field-event-time[\s\S]*?field-content">([^<]+)',
        html,
    ):
        href, title, date, time = ev.group(1), unescape(ev.group(2)), ev.group(3), unescape(ev.group(4))
        key = (date, title.lower())
        if key in seen:
            continue
        seen.add(key)
        url = urljoin("https://www.cavewithoutaname.com/", href)
        rows.append(event_row(
            date, "Cave Without a Name", "Boerne", "Music",
            title, time.lower().replace(" ", ""), url, CAVE_URL, "Ticketed",
        ))
    if rows:
        return rows
    # Fallback: month-grid cells, one day at a time.
    for cell in re.finditer(r'<td[^>]*data-date="(\d{4}-\d{2}-\d{2})"[^>]*>([\s\S]*?)</td>', html):
        date, body = cell.group(1), cell.group(2)
        for ev in re.finditer(
            r'views-field-title[\s\S]*?<a href="([^"]+)">([^<]+)</a>[\s\S]*?field-content">([^<]+)',
            body,
        ):
            href, title, time = ev.group(1), unescape(ev.group(2)), unescape(ev.group(3))
            key = (date, title.lower())
            if key in seen:
                continue
            seen.add(key)
            url = urljoin("https://www.cavewithoutaname.com/", href)
            rows.append(event_row(
                date, "Cave Without a Name", "Boerne", "Music",
                title, time.lower().replace(" ", ""), url, CAVE_URL, "Ticketed",
            ))
    return rows


def scrape_cave():
    html = fetch_text(CAVE_URL, ua=UA_BOT)
    rows = parse_cave_month(html)
    # Also pull the next month grid in case the sidebar is truncated.
    today = today_ct()
    nxt = dt.date(today.year + (1 if today.month == 12 else 0), 1 if today.month == 12 else today.month + 1, 1)
    try:
        extra = parse_cave_month(fetch_text("%s/%04d-%02d" % (CAVE_URL, nxt.year, nxt.month), ua=UA_BOT))
    except Exception:
        extra = []
    seen = {(r["date"], r["act"].lower()) for r in rows}
    for row in extra:
        key = (row["date"], row["act"].lower())
        if key not in seen:
            rows.append(row)
            seen.add(key)
    return rows


def second_saturday(year, month):
    d = dt.date(year, month, 1)
    # weekday(): Mon=0 ... Sat=5
    first_sat = d + dt.timedelta(days=(5 - d.weekday()) % 7)
    return first_sat + dt.timedelta(days=7)


def parse_market_days(today=None):
    """Official schedule: second weekend of the month, February–December."""
    today = today or today_ct()
    end = today + dt.timedelta(days=HORIZON_DAYS)
    rows = []
    year = today.year
    for y in (year, year + 1):
        for month in range(2, 13):
            sat = second_saturday(y, month)
            sun = sat + dt.timedelta(days=1)
            for day, label, time in (
                (sat, "Boerne Market Days (Saturday)", "10am–5pm"),
                (sun, "Boerne Market Days (Sunday)", "10am–4pm"),
            ):
                if today <= day <= end:
                    rows.append(event_row(
                        day.isoformat(), "Boerne Market Days", "Boerne", "Festival/Market",
                        label, time, MARKET_DAYS_URL, MARKET_DAYS_URL, "Free",
                    ))
    return rows


def scrape_market_days():
    # Confirm the official page is reachable; dates come from the published schedule.
    html = fetch_text(MARKET_DAYS_URL)
    if "market days" not in html.lower() and "second weekend" not in html.lower():
        raise RuntimeError("Boerne Market Days page did not look like the official schedule")
    return parse_market_days()


def _window_bounds(today=None):
    today = today or today_ct()
    return today, today + dt.timedelta(days=HORIZON_DAYS)


def _saturdays_in_window(today, end):
    day = today
    while day.weekday() != 5:
        day += dt.timedelta(days=1)
        if day > end:
            return
    while day <= end:
        yield day
        day += dt.timedelta(days=7)


def _tuesdays_in_window(today, end):
    day = today
    while day.weekday() != 1:
        day += dt.timedelta(days=1)
        if day > end:
            return
    while day <= end:
        yield day
        day += dt.timedelta(days=7)


def _nth_weekday(year, month, weekday, n):
    day = dt.date(year, month, 1)
    day += dt.timedelta(days=(weekday - day.weekday()) % 7)
    return day + dt.timedelta(weeks=n - 1)


def _last_weekday(year, month, weekday):
    if month == 12:
        day = dt.date(year + 1, 1, 1) - dt.timedelta(days=1)
    else:
        day = dt.date(year, month + 1, 1) - dt.timedelta(days=1)
    day -= dt.timedelta(days=(day.weekday() - weekday) % 7)
    return day


def load_market_closures(path=None):
    path = pathlib.Path(path) if path else MARKET_CLOSURES_PATH
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def cibolo_closed_dates(year, closures=None):
    """Return Cibolo Farmers Market closure dates for one calendar year."""
    payload = closures if closures is not None else load_market_closures()
    cfg = payload.get("cibolo_farmers_market_at_herff_farm") or payload
    closed = set()
    for raw in cfg.get("closed_dates") or []:
        try:
            day = dt.date.fromisoformat(str(raw))
        except ValueError:
            continue
        if day.year == year:
            closed.add(day)
    rules = cfg.get("rules") or {}
    first_n = int(rules.get("first_saturdays_of_year") or 0)
    last_n = int(rules.get("last_saturdays_of_year") or 0)
    for n in range(1, first_n + 1):
        closed.add(_nth_weekday(year, 1, 5, n))
    last_sat = _last_weekday(year, 12, 5)
    for n in range(last_n):
        closed.add(last_sat - dt.timedelta(weeks=n))
    if rules.get("saturday_after_thanksgiving"):
        thanksgiving = _nth_weekday(year, 11, 3, 4)
        closed.add(thanksgiving + dt.timedelta(days=2))
    if rules.get("july_4_when_saturday"):
        july4 = dt.date(year, 7, 4)
        if july4.weekday() == 5:
            closed.add(july4)
    if rules.get("october_3_when_saturday"):
        oct3 = dt.date(year, 10, 3)
        if oct3.weekday() == 5:
            closed.add(oct3)
    return closed


def is_cibolo_closed(day, closures=None):
    if isinstance(day, str):
        day = dt.date.fromisoformat(day)
    return day in cibolo_closed_dates(day.year, closures=closures)


def _is_cibolo_market_listing(title, location=""):
    title = unescape(title or "")
    location = unescape(location or "")
    blob = "%s %s" % (title, location)
    if CIBOLO_SKIP_RE.search(title):
        return False
    if BOERNE_FM_TITLE_RE.search(title) or "market days" in title.lower():
        return False
    if CIBOLO_TITLE_RE.search(title):
        return True
    if re.search(r"\bfarmers\s+market\b", title, re.I) and "herff" in blob.lower():
        return True
    return False


def _is_boerne_fm_listing(title, location=""):
    title = unescape(title or "")
    location = unescape(location or "")
    if CIBOLO_TITLE_RE.search(title) or "herff" in ("%s %s" % (title, location)).lower():
        return False
    if "market days" in title.lower():
        return False
    return bool(BOERNE_FM_TITLE_RE.search(title))


def _market_row(date, venue, area, act, time, ticket, source):
    return event_row(date, venue, area, "Festival/Market", act, time, ticket, source, "Free")


def parse_cibolo_ical(text, today=None, closures=None):
    today, end = _window_bounds(today)
    rows = []
    seen = set()
    for ev in parse_ical(text):
        title = ev.get("summary") or ""
        if not _is_cibolo_market_listing(title, ev.get("location") or ""):
            continue
        day = ev["start"].date()
        if day < today or day > end or day.weekday() != 5:
            continue
        if is_cibolo_closed(day, closures=closures):
            continue
        key = day.isoformat()
        if key in seen:
            continue
        seen.add(key)
        rows.append(_market_row(
            key, CIBOLO_VENUE, CIBOLO_AREA, "Farmers Market at Herff Farm",
            CIBOLO_TIME, ev.get("url") or CIBOLO_SERIES_HTML, CIBOLO_SERIES_HTML,
        ))
    return rows


def parse_cibolo_html(html, today=None, closures=None):
    today, end = _window_bounds(today)
    cfg = {
        "venue": CIBOLO_VENUE,
        "area": CIBOLO_AREA,
        "category": "Festival/Market",
        "url": CIBOLO_SERIES_HTML,
        "html_fallback": CIBOLO_SERIES_HTML,
    }
    rows = []
    seen = set()
    for raw in parse_boernelife_jsonld(html, cfg):
        if not _is_cibolo_market_listing(raw.get("act") or ""):
            continue
        day = dt.date.fromisoformat(raw["date"])
        if day < today or day > end or day.weekday() != 5:
            continue
        if is_cibolo_closed(day, closures=closures):
            continue
        if raw["date"] in seen:
            continue
        seen.add(raw["date"])
        rows.append(_market_row(
            raw["date"], CIBOLO_VENUE, CIBOLO_AREA, "Farmers Market at Herff Farm",
            CIBOLO_TIME, raw.get("ticket") or CIBOLO_SERIES_HTML, CIBOLO_SERIES_HTML,
        ))
    return rows


def generate_cibolo_saturdays(today=None, closures=None, skip_dates=None):
    today, end = _window_bounds(today)
    skip = set(skip_dates or [])
    rows = []
    for day in _saturdays_in_window(today, end):
        if is_cibolo_closed(day, closures=closures):
            continue
        if day.isoformat() in skip:
            continue
        rows.append(_market_row(
            day.isoformat(), CIBOLO_VENUE, CIBOLO_AREA, "Farmers Market at Herff Farm",
            CIBOLO_TIME, CIBOLO_WEBSITE, CIBOLO_WEBSITE,
        ))
    return rows


def merge_cibolo_listings(scraped, today=None, closures=None):
    """Keep scraped dates, fill gaps when listings are missing or sparse."""
    today, end = _window_bounds(today)
    scraped = [
        row for row in scraped
        if today.isoformat() <= row.get("date", "") <= end.isoformat()
        and not is_cibolo_closed(row.get("date") or "", closures=closures)
    ]
    by_date = {}
    for row in scraped:
        by_date.setdefault(row["date"], row)
    expected = [
        day.isoformat()
        for day in _saturdays_in_window(today, end)
        if not is_cibolo_closed(day, closures=closures)
    ]
    sparse = (not by_date) or (expected and len(by_date) < max(1, (len(expected) + 1) // 2))
    generated = []
    if sparse:
        generated = generate_cibolo_saturdays(
            today=today, closures=closures, skip_dates=set(by_date)
        )
        for row in generated:
            by_date.setdefault(row["date"], row)
    rows = [by_date[key] for key in sorted(by_date)]
    return rows, {
        "scraped": len(scraped),
        "generated": len(generated),
        "sparse": sparse,
    }


def scrape_cibolo_farmers_market(today=None, ical_text=None, html=None, closures=None):
    """Dated Boerne Life listings first; generate open Saturdays only when sparse."""
    today = today or today_ct()
    closures = closures if closures is not None else load_market_closures()
    scraped = []
    errors = []
    if ical_text is not None:
        scraped = parse_cibolo_ical(ical_text, today=today, closures=closures)
    elif html is not None:
        scraped = parse_cibolo_html(html, today=today, closures=closures)
    else:
        for url in (CIBOLO_SERIES_ICAL, CIBOLO_VENUE_ICAL):
            try:
                text = fetch_text(url, ua=UA_BOT, accept="text/calendar,text/html,*/*")
                if "BEGIN:VCALENDAR" not in text:
                    raise RuntimeError("iCal endpoint returned HTML")
                scraped.extend(parse_cibolo_ical(text, today=today, closures=closures))
            except Exception as e:
                errors.append("%s: %s" % (url, e))
        if not scraped:
            for url in (CIBOLO_SERIES_HTML, CIBOLO_VENUE_HTML):
                try:
                    scraped.extend(parse_cibolo_html(
                        fetch_text(url, ua=UA_BOT), today=today, closures=closures
                    ))
                except Exception as e:
                    errors.append("%s: %s" % (url, e))
        # Venue iCal currently lists storytime only; series feed is authoritative.
        deduped = []
        seen = set()
        for row in scraped:
            if row["date"] in seen:
                continue
            seen.add(row["date"])
            deduped.append(row)
        scraped = deduped
    rows, counts = merge_cibolo_listings(scraped, today=today, closures=closures)
    scraped_dates = {row["date"] for row in scraped}
    scrape_cibolo_farmers_market.last_counts = counts
    scrape_cibolo_farmers_market.last_scraped_dates = [row["date"] for row in scraped]
    scrape_cibolo_farmers_market.last_generated_dates = [
        row["date"] for row in rows if row["date"] not in scraped_dates
    ]
    if not rows and errors and ical_text is None and html is None:
        raise RuntimeError("Cibolo Farmers Market sources failed: %s" % "; ".join(errors)[:280])
    return rows


scrape_cibolo_farmers_market.last_counts = None
scrape_cibolo_farmers_market.last_scraped_dates = []
scrape_cibolo_farmers_market.last_generated_dates = []


def parse_boerne_fm_ical(text, today=None):
    today, end = _window_bounds(today)
    rows = []
    seen = set()
    for ev in parse_ical(text):
        title = ev.get("summary") or ""
        location = ev.get("location") or ""
        if not _is_boerne_fm_listing(title, location):
            continue
        day = ev["start"].date()
        if day < today or day > end or day.weekday() != 1:
            continue
        key = day.isoformat()
        if key in seen:
            continue
        seen.add(key)
        rows.append(_market_row(
            key, BOERNE_FM_VENUE, BOERNE_FM_AREA, "Boerne Farmers Market",
            BOERNE_FM_TIME, ev.get("url") or BOERNE_FM_HTML, BOERNE_FM_HTML,
        ))
    return rows


def parse_boerne_fm_html(html, today=None):
    today, end = _window_bounds(today)
    cfg = {
        "venue": BOERNE_FM_VENUE,
        "area": BOERNE_FM_AREA,
        "category": "Festival/Market",
        "url": BOERNE_FM_HTML,
        "html_fallback": BOERNE_FM_HTML,
    }
    rows = []
    seen = set()
    for raw in parse_boernelife_jsonld(html, cfg):
        if not _is_boerne_fm_listing(raw.get("act") or ""):
            continue
        day = dt.date.fromisoformat(raw["date"])
        if day < today or day > end or day.weekday() != 1:
            continue
        if raw["date"] in seen:
            continue
        seen.add(raw["date"])
        rows.append(_market_row(
            raw["date"], BOERNE_FM_VENUE, BOERNE_FM_AREA, "Boerne Farmers Market",
            BOERNE_FM_TIME, raw.get("ticket") or BOERNE_FM_HTML, BOERNE_FM_HTML,
        ))
    return rows


def generate_boerne_fm_tuesdays(today=None):
    today, end = _window_bounds(today)
    rows = []
    for day in _tuesdays_in_window(today, end):
        rows.append(_market_row(
            day.isoformat(), BOERNE_FM_VENUE, BOERNE_FM_AREA, "Boerne Farmers Market",
            BOERNE_FM_TIME, BOERNE_FM_WEBSITE, BOERNE_FM_WEBSITE,
        ))
    return rows


def scrape_boerne_farmers_market(today=None, ical_text=None, html=None):
    """Use dated Boerne Life listings; generate Tuesdays only when the source has none."""
    today = today or today_ct()
    scraped = []
    errors = []
    if ical_text is not None:
        scraped = parse_boerne_fm_ical(ical_text, today=today)
    elif html is not None:
        scraped = parse_boerne_fm_html(html, today=today)
    else:
        try:
            text = fetch_text(BOERNE_FM_ICAL, ua=UA_BOT, accept="text/calendar,text/html,*/*")
            if "BEGIN:VCALENDAR" not in text:
                raise RuntimeError("iCal endpoint returned HTML")
            scraped = parse_boerne_fm_ical(text, today=today)
        except Exception as e:
            errors.append("ical: %s" % e)
        if not scraped:
            try:
                scraped = parse_boerne_fm_html(fetch_text(BOERNE_FM_HTML, ua=UA_BOT), today=today)
            except Exception as e:
                errors.append("html: %s" % e)
    generated = []
    if not scraped:
        generated = generate_boerne_fm_tuesdays(today=today)
        rows = generated
    else:
        rows = scraped
    scrape_boerne_farmers_market.last_counts = {
        "scraped": len(scraped),
        "generated": len(generated),
    }
    scrape_boerne_farmers_market.last_scraped_dates = [r["date"] for r in scraped]
    scrape_boerne_farmers_market.last_generated_dates = [r["date"] for r in generated]
    if not rows and errors and ical_text is None and html is None:
        raise RuntimeError("Boerne Farmers Market sources failed: %s" % "; ".join(errors)[:280])
    return rows


scrape_boerne_farmers_market.last_counts = None
scrape_boerne_farmers_market.last_scraped_dates = []
scrape_boerne_farmers_market.last_generated_dates = []


def load_market_schedules(path=None):
    path = pathlib.Path(path) if path else MARKET_SCHEDULES_PATH
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _html_text(html):
    text = re.sub(r"(?is)<script[^>]*>.*?</script>", " ", html or "")
    text = re.sub(r"(?is)<style[^>]*>.*?</style>", " ", text)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    return unescape(text)


def _fetch_market_html(urls, ua=None):
    errors = []
    for url in urls:
        try:
            r = fetch_response(url, ua=ua or UA_CHROME)
            text = r.text or ""
            if looks_like_challenge(r.status_code, text) or r.status_code >= 400:
                raise RuntimeError("blocked or unavailable (%s)" % r.status_code)
            if text.strip():
                return text
        except Exception as e:
            errors.append("%s: %s" % (url, e))
        try:
            r = fetch_impersonated(url)
            text = r.text or ""
            if looks_like_challenge(r.status_code, text) or r.status_code >= 400:
                raise RuntimeError("blocked or unavailable (%s)" % r.status_code)
            if text.strip():
                return text
        except Exception as e:
            errors.append("%s impersonated: %s" % (url, e))
    raise RuntimeError("; ".join(errors)[:280] or "market page unavailable")


def _weekend_days(saturday):
    return [saturday, saturday + dt.timedelta(days=1)]


def full_weekends_in_month(year, month):
    """Saturday-Sunday pairs where both days fall in the same month."""
    day = dt.date(year, month, 1)
    out = []
    while day.month == month:
        if day.weekday() == 5:
            sunday = day + dt.timedelta(days=1)
            if sunday.month == month:
                out.append(day)
        day += dt.timedelta(days=1)
    return out


def third_full_weekend_saturday(year, month):
    weekends = full_weekends_in_month(year, month)
    if len(weekends) < 3:
        return None
    return weekends[2]


def first_full_weekend_saturday(year, month):
    weekends = full_weekends_in_month(year, month)
    return weekends[0] if weekends else None


def _in_window_day(day, today, end):
    return today <= day <= end


def _stamp_counts(fn, scraped, generated, rows):
    fn.last_counts = {"scraped": len(scraped), "generated": len(generated)}
    fn.last_scraped_dates = [row["date"] for row in scraped]
    fn.last_generated_dates = [row["date"] for row in generated]
    return rows


def parse_gruene_market_days(html, today=None):
    today, end = _window_bounds(today)
    text = _html_text(html)
    rows = []
    seen = set()
    pattern = re.compile(
        r"(January|February|March|April|May|June|July|August|September|October|November|December)"
        r"\s+(\d{1,2})\s*(?:&|and|-|–)\s*(\d{1,2})",
        re.I,
    )
    year_match = re.search(r"(20\d{2})\s+Dates", text, re.I)
    default_year = int(year_match.group(1)) if year_match else today.year
    for match in pattern.finditer(text):
        month = MONTH_NAME_TO_NUM[match.group(1).lower()]
        year = default_year
        if month < today.month and default_year == today.year and today.month >= 11:
            year = today.year + 1
        try:
            start = dt.date(year, month, int(match.group(2)))
            finish = dt.date(year, month, int(match.group(3)))
        except ValueError:
            continue
        for day in (start, finish):
            if not _in_window_day(day, today, end) or day.isoformat() in seen:
                continue
            seen.add(day.isoformat())
            label = "Gruene Market Days (%s)" % day.strftime("%A")
            rows.append(_market_row(
                day.isoformat(), GRUENE_MD_VENUE, GRUENE_MD_AREA, label,
                "10am–5pm", GRUENE_MD_URL, GRUENE_MD_URL,
            ))
    rows.sort(key=lambda row: row["date"])
    return rows


def generate_gruene_market_days(today=None, schedules=None):
    today, end = _window_bounds(today)
    cfg = (schedules or load_market_schedules()).get("gruene_market_days") or {}
    months = set(cfg.get("months_third_full_weekend") or [2, 3, 4, 5, 6, 7, 8, 9, 10, 11])
    skip = set(cfg.get("skip_months") or [1])
    rows = []
    for year in (today.year, today.year + 1):
        for month in range(1, 13):
            saturdays = []
            if month in skip:
                continue
            if month in months:
                sat = third_full_weekend_saturday(year, month)
                if sat:
                    saturdays.append(sat)
            if month == 12 and cfg.get("december_first_weekend", True):
                sat = first_full_weekend_saturday(year, 12)
                if sat:
                    saturdays.append(sat)
            for sat in saturdays:
                for day in _weekend_days(sat):
                    if not _in_window_day(day, today, end):
                        continue
                    label = "Gruene Market Days (%s)" % day.strftime("%A")
                    rows.append(_market_row(
                        day.isoformat(), GRUENE_MD_VENUE, GRUENE_MD_AREA, label,
                        cfg.get("time") or "10am–5pm", GRUENE_MD_URL, GRUENE_MD_URL,
                    ))
    rows.sort(key=lambda row: row["date"])
    return rows


def scrape_gruene_market_days(today=None, html=None, schedules=None):
    today = today or today_ct()
    schedules = schedules if schedules is not None else load_market_schedules()
    scraped = []
    generated = []
    if html is not None:
        scraped = parse_gruene_market_days(html, today=today)
    else:
        try:
            page = _fetch_market_html([GRUENE_MD_URL, GRUENE_MD_URL_WWW])
            scraped = parse_gruene_market_days(page, today=today)
        except Exception as e:
            log("Gruene Market Days source failed (%s); using generated fallback" % e)
            scraped = []
    if scraped:
        rows = scraped
    else:
        generated = generate_gruene_market_days(today=today, schedules=schedules)
        rows = generated
    return _stamp_counts(scrape_gruene_market_days, scraped, generated, rows)


scrape_gruene_market_days.last_counts = None
scrape_gruene_market_days.last_scraped_dates = []
scrape_gruene_market_days.last_generated_dates = []


def _fbg_rows_for_range(start, finish, today, end, source):
    rows = []
    day = start
    while day <= finish:
        if _in_window_day(day, today, end):
            time = "9am–4pm" if day.weekday() == 6 else "9am–5pm"
            label = "Fredericksburg Trade Days (%s)" % day.strftime("%A")
            rows.append(_market_row(
                day.isoformat(), FBG_TD_VENUE, FBG_TD_AREA, label, time, source, source,
            ))
        day += dt.timedelta(days=1)
    return rows


def parse_fbg_trade_days(html, today=None):
    today, end = _window_bounds(today)
    text = _html_text(html)
    year_match = re.search(r"(20\d{2})\s+Dates", text, re.I)
    if not year_match:
        return []
    year = int(year_match.group(1))
    rows = []
    seen = set()
    pattern = re.compile(
        r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+"
        r"(\d{1,2})\s*[-–]\s*(\d{1,2})\b",
        re.I,
    )
    section = text[year_match.end():]
    for match in pattern.finditer(section):
        month = MONTH_NAME_TO_NUM[match.group(1)[:3].lower()]
        try:
            start = dt.date(year, month, int(match.group(2)))
            finish = dt.date(year, month, int(match.group(3)))
        except ValueError:
            continue
        if finish < start:
            continue
        for row in _fbg_rows_for_range(start, finish, today, end, FBG_TD_URL):
            if row["date"] in seen:
                continue
            seen.add(row["date"])
            rows.append(row)
    rows.sort(key=lambda row: row["date"])
    return rows


def generate_fbg_trade_days(today=None, schedules=None):
    today, end = _window_bounds(today)
    rows = []
    seen = set()
    for year in (today.year, today.year + 1):
        saturdays = []
        for month in range(1, 13):
            saturdays.append(_nth_weekday(year, month, 5, 3))
        thanksgiving = _nth_weekday(year, 11, 3, 4)
        after = thanksgiving + dt.timedelta(days=2)
        # Weekend after Thanksgiving runs Friday-Sunday; Saturday is the day after Friday.
        friday = thanksgiving + dt.timedelta(days=1)
        saturdays.append(friday + dt.timedelta(days=1))
        for sat in saturdays:
            start = sat - dt.timedelta(days=1)
            finish = sat + dt.timedelta(days=1)
            for row in _fbg_rows_for_range(start, finish, today, end, FBG_TD_URL):
                if row["date"] in seen:
                    continue
                seen.add(row["date"])
                rows.append(row)
    rows.sort(key=lambda row: row["date"])
    return rows


def scrape_fbg_trade_days(today=None, html=None, schedules=None):
    today = today or today_ct()
    scraped = []
    generated = []
    if html is not None:
        scraped = parse_fbg_trade_days(html, today=today)
    else:
        try:
            scraped = parse_fbg_trade_days(_fetch_market_html([FBG_TD_URL, FBG_TD_URL + "/"]), today=today)
        except Exception as e:
            log("Fredericksburg Trade Days source failed (%s); using generated fallback" % e)
            scraped = []
    if scraped:
        rows = scraped
    else:
        generated = generate_fbg_trade_days(today=today, schedules=schedules)
        rows = generated
    return _stamp_counts(scrape_fbg_trade_days, scraped, generated, rows)


scrape_fbg_trade_days.last_counts = None
scrape_fbg_trade_days.last_scraped_dates = []
scrape_fbg_trade_days.last_generated_dates = []


def generate_nb_farmers_market(today=None, schedules=None):
    today, end = _window_bounds(today)
    cfg = (schedules or load_market_schedules()).get("new_braunfels_farmers_market") or {}
    rows = []
    for day in _saturdays_in_window(today, end):
        rows.append(_market_row(
            day.isoformat(), NB_FM_VENUE, NB_FM_AREA, "New Braunfels Farmers Market",
            cfg.get("time") or "9am–1pm", NB_FM_URL, NB_FM_URL,
        ))
    return rows


def parse_nb_holiday_markets(html, today=None):
    today, end = _window_bounds(today)
    text = _html_text(html)
    rows = []
    seen = set()
    pattern = re.compile(
        r"(\d{1,2})/(\d{1,2})/(\d{2,4})\s*[-–]\s*[^N]{0,40}NBFM Holiday Market",
        re.I,
    )
    for match in pattern.finditer(text):
        month, day, year = int(match.group(1)), int(match.group(2)), int(match.group(3))
        if year < 100:
            year += 2000
        try:
            when = dt.date(year, month, day)
        except ValueError:
            continue
        if not _in_window_day(when, today, end) or when.isoformat() in seen:
            continue
        seen.add(when.isoformat())
        rows.append(_market_row(
            when.isoformat(), NB_FM_VENUE, NB_FM_AREA, "NBFM Holiday Market",
            "5pm–9pm", NB_FM_EVENTS_URL, NB_FM_EVENTS_URL,
        ))
    return rows


def scrape_nb_farmers_market(today=None, events_html=None, schedules=None):
    today = today or today_ct()
    generated = generate_nb_farmers_market(today=today, schedules=schedules)
    scraped = []
    html = events_html
    if html is None:
        try:
            html = _fetch_market_html([NB_FM_EVENTS_URL, "https://www.nbfarmersmarket.com/events-2"])
        except Exception as e:
            log("New Braunfels holiday market page failed (%s); skipping holiday nights" % e)
            html = ""
    if html:
        scraped = parse_nb_holiday_markets(html, today=today)
    rows = generated + scraped
    rows.sort(key=lambda row: (row["date"], row["act"]))
    # Saturday markets are generated because the site publishes no dated Saturday list.
    return _stamp_counts(scrape_nb_farmers_market, scraped, generated, rows)


scrape_nb_farmers_market.last_counts = None
scrape_nb_farmers_market.last_scraped_dates = []
scrape_nb_farmers_market.last_generated_dates = []


def parse_helotes_marketplace(html, today=None):
    today, end = _window_bounds(today)
    text = _html_text(html)
    rows = []
    canceled = set()
    seen = set()
    month_heads = list(re.finditer(
        r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+(20\d{2})\b",
        text,
        re.I,
    ))
    for index, match in enumerate(month_heads):
        month = MONTH_NAME_TO_NUM[match.group(1).lower()]
        year = int(match.group(2))
        stop = month_heads[index + 1].start() if index + 1 < len(month_heads) else len(text)
        chunk = text[match.end():stop]
        if re.search(r"\bcanceled\b", chunk, re.I):
            canceled.add((year, month))
            continue
        date_match = re.search(
            r"Saturday,\s+(January|February|March|April|May|June|July|August|September|October|November|December)"
            r"\s+(\d{1,2})",
            chunk,
            re.I,
        )
        if not date_match:
            continue
        try:
            day = dt.date(year, month, int(date_match.group(2)))
        except ValueError:
            continue
        if not _in_window_day(day, today, end) or day.isoformat() in seen:
            continue
        seen.add(day.isoformat())
        rows.append(_market_row(
            day.isoformat(), HELOTES_MP_VENUE, HELOTES_MP_AREA, "Helotes MarketPlace",
            "9am–3pm", HELOTES_MP_URL, HELOTES_MP_URL,
        ))
    return rows, canceled


def generate_helotes_marketplace(today=None, schedules=None, skip_months=None, skip_dates=None):
    today, end = _window_bounds(today)
    cfg = (schedules or load_market_schedules()).get("helotes_marketplace") or {}
    skip_months = set(skip_months or [])
    skip_dates = set(skip_dates or [])
    generated_skips = cfg.get("generated_skip_months") or {}
    rows = []
    for year in (today.year, today.year + 1):
        year_skips = set(generated_skips.get(str(year)) or [])
        for month in range(1, 13):
            if (year, month) in skip_months or month in year_skips:
                continue
            day = _nth_weekday(year, month, 5, 1)
            if not _in_window_day(day, today, end) or day.isoformat() in skip_dates:
                continue
            rows.append(_market_row(
                day.isoformat(), HELOTES_MP_VENUE, HELOTES_MP_AREA, "Helotes MarketPlace",
                cfg.get("time") or "9am–3pm", HELOTES_MP_URL, HELOTES_MP_URL,
            ))
    return rows


def scrape_helotes_marketplace(today=None, html=None, schedules=None):
    today = today or today_ct()
    schedules = schedules if schedules is not None else load_market_schedules()
    scraped = []
    canceled = set()
    if html is None:
        try:
            html = _fetch_market_html([HELOTES_MP_URL, "https://www.helotesmarketplace.com/schedule/"])
        except Exception as e:
            log("Helotes MarketPlace source failed (%s); generating first Saturdays" % e)
            html = ""
    if html:
        scraped, canceled = parse_helotes_marketplace(html, today=today)
    scraped_months = set(canceled)
    if html:
        text = _html_text(html)
        month_heads = list(re.finditer(
            r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+(20\d{2})\b",
            text,
            re.I,
        ))
        for index, match in enumerate(month_heads):
            month = MONTH_NAME_TO_NUM[match.group(1).lower()]
            year = int(match.group(2))
            stop = month_heads[index + 1].start() if index + 1 < len(month_heads) else len(text)
            chunk = text[match.end():stop]
            if re.search(r"Saturday,\s+", chunk, re.I) or re.search(r"\bcanceled\b", chunk, re.I):
                scraped_months.add((year, month))
    generated = []
    for row in generate_helotes_marketplace(today=today, schedules=schedules, skip_months=canceled):
        day = dt.date.fromisoformat(row["date"])
        if (day.year, day.month) in scraped_months:
            continue
        generated.append(row)
    by_date = {row["date"]: row for row in generated}
    for row in scraped:
        by_date[row["date"]] = row
    rows = [by_date[key] for key in sorted(by_date)]
    return _stamp_counts(scrape_helotes_marketplace, scraped, generated, rows)


scrape_helotes_marketplace.last_counts = None
scrape_helotes_marketplace.last_scraped_dates = []
scrape_helotes_marketplace.last_generated_dates = []


def parse_bandera_market_days(html, today=None, schedules=None):
    today, end = _window_bounds(today)
    text = _html_text(html)
    cfg = (schedules or load_market_schedules()).get("bandera_market_days") or {}
    jubilee = set(cfg.get("jubilee_dates") or [])
    rows = []
    seen = set()
    section = text
    marker = re.search(r"Coming in (20\d{2})| (20\d{2}) Market Schedule", text, re.I)
    # Prefer the latest posted year block when both 2026 and 2027 appear.
    year_blocks = list(re.finditer(r"(?:Coming in|Market Schedule)\s*(20\d{2})|(20\d{2})\s+Market Schedule", text, re.I))
    if "Coming in 2027" in text or "2027" in text:
        idx = text.find("Coming in 2027")
        if idx < 0:
            idx = text.find("2027")
        section = text[idx:]
    for match in re.finditer(
        r"(January|February|March|April|May|June|July|August|September|October|November|December)"
        r"\s+(\d{1,2}),\s+(20\d{2})",
        section,
        re.I,
    ):
        month = MONTH_NAME_TO_NUM[match.group(1).lower()]
        try:
            day = dt.date(int(match.group(3)), month, int(match.group(2)))
        except ValueError:
            continue
        if day.isoformat() in seen:
            continue
        seen.add(day.isoformat())
        if not _in_window_day(day, today, end):
            continue
        label = "Bandera Christmas Jubilee" if day.isoformat() in jubilee or day.month == 12 else "Bandera Market Days"
        rows.append(_market_row(
            day.isoformat(), BANDERA_MD_VENUE, BANDERA_MD_AREA, label,
            cfg.get("time") or "9am–4pm", BANDERA_MD_URL, BANDERA_MD_URL,
        ))
    rows.sort(key=lambda row: row["date"])
    return rows


def seed_bandera_market_days(today=None, schedules=None):
    today, end = _window_bounds(today)
    cfg = (schedules or load_market_schedules()).get("bandera_market_days") or {}
    jubilee = set(cfg.get("jubilee_dates") or [])
    rows = []
    for raw in cfg.get("seed_dates") or []:
        day = dt.date.fromisoformat(raw)
        if not _in_window_day(day, today, end):
            continue
        label = "Bandera Christmas Jubilee" if raw in jubilee else "Bandera Market Days"
        rows.append(_market_row(
            raw, BANDERA_MD_VENUE, BANDERA_MD_AREA, label,
            cfg.get("time") or "9am–4pm", BANDERA_MD_URL, BANDERA_MD_URL,
        ))
    return rows


def scrape_bandera_market_days(today=None, html=None, schedules=None):
    today = today or today_ct()
    schedules = schedules if schedules is not None else load_market_schedules()
    scraped = []
    generated = []
    if html is None:
        try:
            html = _fetch_market_html([BANDERA_MD_URL])
        except Exception as e:
            log("Bandera Market Days source failed (%s); using posted seed dates" % e)
            html = ""
    if html:
        scraped = parse_bandera_market_days(html, today=today, schedules=schedules)
        # Parsing succeeded if the page contained the known 2027 dates, even when none fall in-window.
        parsed_any = bool(re.search(r"March\s+6,\s+2027", _html_text(html)))
    else:
        parsed_any = False
    if parsed_any:
        rows = scraped
    else:
        generated = seed_bandera_market_days(today=today, schedules=schedules)
        rows = generated
    return _stamp_counts(scrape_bandera_market_days, scraped if parsed_any else [], generated, rows)


scrape_bandera_market_days.last_counts = None
scrape_bandera_market_days.last_scraped_dates = []
scrape_bandera_market_days.last_generated_dates = []


def _parse_month_day_year(label):
    text = unescape(re.sub(r"<[^>]+>", " ", label or ""))
    match = re.search(
        r"(January|February|March|April|May|June|July|August|September|October|November|December|"
        r"Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})",
        text,
        re.I,
    )
    if not match:
        return None
    months = {
        "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
        "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
    }
    month = months[match.group(1)[:3].lower()]
    try:
        return dt.date(int(match.group(3)), month, int(match.group(2)))
    except ValueError:
        return None


def _eleventh_street_dates(label):
    text = unescape(re.sub(r"<br\s*/?>", " ", label or "", flags=re.I))
    text = re.sub(r"<[^>]+>", " ", text)
    found = []
    for match in re.finditer(
        r"(January|February|March|April|May|June|July|August|September|October|November|December|"
        r"Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})",
        text,
        re.I,
    ):
        day = _parse_month_day_year(match.group(0))
        if day:
            found.append(day)
    if not found:
        return []
    start, end = found[0], found[-1]
    if end < start:
        start, end = end, start
    days = []
    cursor = start
    while cursor <= end:
        days.append(cursor)
        cursor += dt.timedelta(days=1)
        if len(days) > 14:
            break
    return days


def _eleventh_street_skip(title, ticket=""):
    low = (title or "").strip().lower()
    href = (ticket or "").strip().lower()
    if not low:
        return True
    if "wildapricot.org" in href:
        return True
    skip_bits = (
        "application",
        "vendor registration",
        "parade application",
        "registration form",
    )
    return any(bit in low for bit in skip_bits)


def _eleventh_street_category(title, days):
    low = (title or "").lower()
    if len(days) > 1 or "mardi gras" in low:
        return "Festival/Market"
    return "Music"


def _clean_ticket_url(url):
    href = unescape(url or "").strip()
    if not href:
        return ""
    href = href.split("#", 1)[0]
    if "outhousetickets.com" in href.lower() and "?" in href:
        href = href.split("?", 1)[0]
    return href


def parse_11th_street(html):
    """Parse 11th Street Cowboy Bar's WordPress /event-schedule/ accordion list."""
    if "11thstreetcowboybar.com/" == (html or "").strip():
        raise RuntimeError("11th Street Cowboy Bar parser refuses the bare homepage")
    rows = []
    seen = set()
    sections = re.split(r'class="accordion-section tour-date"', html or "")[1:]
    if not sections:
        sections = re.split(r"accordion-section tour-date", html or "")[1:]
    for section in sections:
        date_m = re.search(r'class="col-sm-12 col-date">([\s\S]*?)</div>', section)
        title_m = re.search(r'class="col-sm-12 artist-event">([\s\S]*?)</div>', section)
        if not date_m or not title_m:
            continue
        title = unescape(re.sub(r"<[^>]+>", " ", title_m.group(1)))
        ticket_m = re.search(r'href="([^"]+)"[^>]*>\s*Buy Tickets', section, re.I)
        ticket = _clean_ticket_url(ticket_m.group(1) if ticket_m else "")
        if _eleventh_street_skip(title, ticket):
            continue
        days = _eleventh_street_dates(date_m.group(1))
        if not days:
            continue
        time_m = re.search(
            r'class="col-sm-12 artist-event">[\s\S]*?</div>\s*<div class="col-sm-12">([\s\S]*?)</div>',
            section,
        )
        time = ""
        if time_m:
            time = unescape(re.sub(r"<[^>]+>", " ", time_m.group(1)))
        category = _eleventh_street_category(title, days)
        price = "Ticketed" if ticket else ""
        source = ELEVENTH_STREET_URL
        for day in days:
            key = (day.isoformat(), title.lower())
            if key in seen:
                continue
            seen.add(key)
            rows.append(event_row(
                day.isoformat(), ELEVENTH_STREET_VENUE, "Bandera", category,
                title, time, ticket or source, source, price,
            ))
    return rows


def _eleventh_street_html_ok(html):
    low = (html or "").lower()
    if looks_like_challenge(200, html):
        return False
    return "artist-event" in low or "upcoming events" in low


OUTHOUSE_EVENT_ID_RE = re.compile(
    r"outhousetickets\.com/events/([^/?#]+)",
    re.I,
)


def outhouse_event_page_url(ticket):
    match = OUTHOUSE_EVENT_ID_RE.search(ticket or "")
    if not match:
        return ""
    return "https://events.outhousetickets.com/e/" + match.group(1)


def parse_outhouse_event_page(html):
    """Read start/end clocks from an Outhouse Tickets event page JSON-LD block."""
    blocks = re.findall(
        r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>([\s\S]*?)</script>',
        html or "",
        re.I,
    )
    for raw in blocks:
        try:
            data = json.loads(raw)
        except Exception:
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            start = (item.get("startDate") or "").strip()
            end = (item.get("endDate") or "").strip()
            if not start:
                continue
            return {"start": start, "end": end}
    return {}


def _clock_from_iso(stamp):
    raw = (stamp or "").strip()
    if "T" not in raw:
        return "", ""
    date = raw[:10]
    clock = raw.split("T", 1)[1]
    hour_s, minute_s = clock[:2], clock[3:5] if len(clock) >= 5 else "00"
    try:
        hour, minute = int(hour_s), int(minute_s)
    except ValueError:
        return date, ""
    suffix = "am" if hour < 12 else "pm"
    display_hour = hour % 12 or 12
    time = "%d:%02d%s" % (display_hour, minute, suffix) if minute else "%d%s" % (display_hour, suffix)
    return date, time.replace(":00", "")


def fill_11th_street_times_from_tickets(rows, getter=None):
    """Fill blank 11th Street times from the linked Outhouse Tickets event page."""
    getter = getter or (lambda url: fetch_text(url, ua=UA_CHROME))
    cache = {}
    for row in rows or []:
        if (row.get("time") or "").strip():
            continue
        page_url = outhouse_event_page_url(row.get("ticket") or "")
        if not page_url:
            continue
        if page_url not in cache:
            try:
                cache[page_url] = parse_outhouse_event_page(getter(page_url))
            except Exception:
                cache[page_url] = {}
        info = cache[page_url] or {}
        start_date, start_time = _clock_from_iso(info.get("start") or "")
        end_date, _end_time = _clock_from_iso(info.get("end") or "")
        if not start_time or start_date != (row.get("date") or ""):
            continue
        # Multi-day tickets publish a weekend window, not a Friday/Saturday showtime.
        if end_date and end_date != start_date and (row.get("date") or "") != start_date:
            continue
        row["time"] = start_time
    return rows


def scrape_11th_street():
    html = None
    errors = []
    try:
        candidate = fetch_text(ELEVENTH_STREET_URL, ua=UA_CHROME)
        if _eleventh_street_html_ok(candidate):
            html = candidate
        else:
            errors.append("plain fetch returned a challenge or empty schedule")
    except Exception as e:
        errors.append(str(e))
    if html is None:
        try:
            candidate = fetch_impersonated(ELEVENTH_STREET_URL).text
            if _eleventh_street_html_ok(candidate):
                html = candidate
            else:
                errors.append("impersonated fetch returned a challenge or empty schedule")
        except Exception as impersonated:
            errors.append(str(impersonated))
    if not html:
        raise RuntimeError("11th Street Cowboy Bar schedule fetch failed: %s" % "; ".join(errors)[:280])
    rows = parse_11th_street(html)
    if not rows:
        raise RuntimeError("11th Street Cowboy Bar parsed 0 events")
    return fill_11th_street_times_from_tickets(rows)


def fetch_flying_l_response(url, accept=None, timeout=30):
    """Fetch Flying L Tribe JSON with a browser UA, then curl_cffi if challenged."""
    import requests
    headers = {
        "User-Agent": UA_CHROME,
        "Accept": accept or "application/json,text/html,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    last_error = None
    try:
        response = requests.get(url, timeout=timeout, headers=headers)
        if not looks_like_challenge(response.status_code, response.text) and response.status_code < 400:
            return response
        last_error = RuntimeError("Flying L request blocked (%s) for %s" % (response.status_code, url))
    except Exception as e:
        last_error = e
    try:
        return fetch_impersonated(url, accept=accept or "application/json,*/*", timeout=timeout)
    except Exception as e:
        if last_error:
            raise RuntimeError("Flying L fetch failed (%s); impersonation also failed (%s)" % (last_error, e)) from e
        raise


def _flying_l_time(item):
    start_s = item.get("start_date") or ""
    end_s = item.get("end_date") or ""
    try:
        start = to_ct(dt.datetime.fromisoformat(start_s.replace(" ", "T")))
    except Exception:
        return ""
    if item.get("all_day"):
        return "All day"
    start_label = start.strftime("%-I:%M%p").lower().replace(":00", "")
    if not end_s:
        return start_label
    try:
        end = to_ct(dt.datetime.fromisoformat(end_s.replace(" ", "T")))
    except Exception:
        return start_label
    end_label = end.strftime("%-I:%M%p").lower().replace(":00", "")
    if end_label and end_label != start_label:
        return "%s–%s" % (start_label, end_label)
    return start_label


def _flying_l_price(item):
    cost = unescape(item.get("cost") or "")
    desc = unescape(re.sub(r"<[^>]+>", " ", item.get("description") or "")).lower()
    if cost:
        if cost.lower() in ("free", "$0", "$0.00", "0", "no cover", "no cover charge"):
            return "Free"
        return cost
    if "no cover" in desc or "free" in desc:
        return "Free"
    cats = item.get("categories") or []
    cat_names = []
    for cat in cats:
        if isinstance(cat, dict):
            cat_names.append(str(cat.get("name") or ""))
        else:
            cat_names.append(str(cat))
    if any("free" in name.lower() for name in cat_names):
        return "Free"
    title = unescape(item.get("title") or "").lower()
    if "live music" in title or any("live music" in name.lower() for name in cat_names):
        return "Free"
    return ""


def _flying_l_category(item):
    title = unescape(item.get("title") or "").lower()
    cats = item.get("categories") or []
    cat_names = " ".join(
        str(cat.get("name") if isinstance(cat, dict) else cat) for cat in cats
    ).lower()
    blob = "%s %s" % (title, cat_names)
    if any(hint in blob for hint in ("live music", "concert", "band")) or "music" in blob:
        return "Music"
    if any(hint in blob for hint in ("market", "festival", "parade")):
        return "Festival/Market"
    return "Music"


def parse_flying_l_tribe(payload, today=None):
    """Parse Flying L Ranch Tribe Events JSON, skipping no-live-music placeholders."""
    today = today or today_ct()
    if isinstance(payload, str):
        payload = json.loads(payload)
    events = payload.get("events") if isinstance(payload, dict) else payload
    if not isinstance(events, list):
        raise RuntimeError("Flying L Tribe REST payload missing events")
    rows = []
    seen = set()
    for item in events:
        if not isinstance(item, dict):
            continue
        name = unescape(item.get("title") or "")
        if not name:
            continue
        if name.lower().startswith("no live music tonight"):
            continue
        start_s = item.get("start_date") or ""
        try:
            start = to_ct(dt.datetime.fromisoformat(start_s.replace(" ", "T")))
        except Exception:
            continue
        if start.date() < today - dt.timedelta(days=1):
            continue
        url = item.get("url") or FLYING_L_CALENDAR
        key = (start.strftime("%Y-%m-%d"), name.lower(), url)
        if key in seen:
            continue
        seen.add(key)
        rows.append(event_row(
            start.strftime("%Y-%m-%d"), FLYING_L_VENUE, "Bandera", _flying_l_category(item),
            name, _flying_l_time(item), url, FLYING_L_CALENDAR, _flying_l_price(item),
        ))
    return rows


def scrape_flying_l(today=None, getter=None):
    today = today or today_ct()
    # Fetch every upcoming Tribe page; collect() still applies the site horizon.
    url = "%s?per_page=50&start_date=%s" % (FLYING_L_REST, today.isoformat())
    getter = getter or (lambda u, **kw: fetch_flying_l_response(u, accept=kw.get("accept")))
    rows = []
    pages = 0
    while url and pages < 8:
        response = getter(url, accept="application/json,*/*")
        payload = response.json() if hasattr(response, "json") else response
        rows.extend(parse_flying_l_tribe(payload, today=today))
        url = payload.get("next_rest_url") if isinstance(payload, dict) else None
        pages += 1
    if not rows:
        raise RuntimeError("Flying L Ranch Tribe REST parsed 0 events")
    return rows


VISIT_BANDERA_VENUE_ALIASES = {
    "arkey blue's silver dollar": ARKEY_BLUE_VENUE,
    "arkey blues silver dollar": ARKEY_BLUE_VENUE,
    "the longhorn at way back texas": LONGHORN_VENUE,
    "longhorn at way back texas": LONGHORN_VENUE,
    "the first national ice haus": ICE_HAUS_VENUE,
    "first national ice haus": ICE_HAUS_VENUE,
    "first national ice house": ICE_HAUS_VENUE,
    "wildhorse saloon": WILDHORSE_VENUE,
    "wild horse saloon": WILDHORSE_VENUE,
    "11th street cowboy bar": ELEVENTH_STREET_VENUE,
}
BANDERA_PDF_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}
BANDERA_PDF_WEEK_RE = re.compile(
    r"(January|February|March|April|May|June|July|August|September|October|November|December)"
    r"\s+(\d{1,2})\s*[-–]\s*(?:(January|February|March|April|May|June|July|August|September|"
    r"October|November|December)\s+)?(\d{1,2}),\s*(\d{4})",
    re.I,
)
BANDERA_PDF_DAY_RE = re.compile(
    r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b",
    re.I,
)
BANDERA_PDF_TIME_RE = re.compile(
    r"(?P<time>\d{1,2}(?::\d{2})?\s*(?:am|pm)?\s*[-–]\s*\d{1,2}(?::\d{2})?\s*(?:am|pm)"
    r"|\d{1,2}(?::\d{2})?\s*(?:am|pm))",
    re.I,
)
BANDERA_PDF_EVENT_FILLER_RE = re.compile(
    r"""
    \bkaraoke\b
    | \bpoker\b
    | \b(?:texas\s+)?hold\s*['’]?\s*em\b
    | \bbingo\b
    | \bsingo\b
    | \bdarts?\b
    | \bpool\b
    | \bbilliards?\b
    | \b(?:3|8|9)[-\s]?ball\b
    | \btrivia\b
    | \bwatch\s+part(?:y|ies)\b
    | \bopen[-\s]?mic\b
    | \btournament\b
    | \bapa\s+league\b
    | \bgame\s+night\b
    | \bkrazzy\s+kim\b
    | \bchristmas\s+at\s+11th\b
    | \bclosed\b
    | \bdoors\s+open\b
    """,
    re.I | re.VERBOSE,
)
BANDERA_PDF_LABEL_FILLER_RE = re.compile(
    r"""
    \bsteak\s+night\b
    | \btaco\s+bar\b
    | \bpotluck(?:\s+dinner)?\b
    | \bmonday\s+madness\b
    | \bwestern\s+wednesday\b
    | \bladies\s+night\b
    | \bsunday\s+funday\b
    """,
    re.I | re.VERBOSE,
)
BANDERA_PDF_GENERIC_ACT_RE = re.compile(
    r"^(?:live\s+)?(?:music\s+)?jam(?:\s+session)?$|^acoustic\s+jam(?:\s+session)?$",
    re.I,
)
BANDERA_PDF_HREF_RE = re.compile(r"""href\s*=\s*["']([^"']+)["']""", re.I)
BANDERA_ACT_STOPWORDS = {
    "the", "and", "band", "live", "music", "with", "night", "show", "featuring", "ft",
}


def _bandera_pdf_norm(value):
    text = htmlmod.unescape(str(value or ""))
    text = (
        text.replace("\u2019", "'")
        .replace("\u2018", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u00a0", " ")
    )
    return re.sub(r"\s+", " ", text).strip()


def _bandera_pdf_venue_key(value):
    text = _bandera_pdf_norm(value).lower()
    text = text.replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def match_visit_bandera_venue(label):
    first = _bandera_pdf_norm((label or "").splitlines()[0] if label else "")
    key = _bandera_pdf_venue_key(first)
    aliases = {
        _bandera_pdf_venue_key(alias): venue
        for alias, venue in VISIT_BANDERA_VENUE_ALIASES.items()
    }
    if key in aliases:
        return aliases[key]
    for alias, venue in aliases.items():
        if key.startswith(alias):
            return venue
    return ""


def discover_visit_bandera_pdf_url(html, base_url=None):
    """Find the current Weekly Entertainment Guide PDF on the Visit Bandera index page."""
    base_url = base_url or VISIT_BANDERA_WEEKLY_URL
    text = htmlmod.unescape(html or "")
    candidates = []
    for href in BANDERA_PDF_HREF_RE.findall(text):
        url = urljoin(base_url, href.strip())
        low = url.lower()
        if "files.ashx" in low and (".pdf" in low or "f=" in low):
            if re.search(r"[?&]f=[^&]+\.pdf\b", low) or low.endswith(".pdf"):
                candidates.append(url)
        elif ".pdf" in low:
            candidates.append(url)
    if not candidates:
        raise RuntimeError("Visit Bandera weekly calendar PDF link missing")
    ranked = []
    for url in candidates:
        low = url.lower()
        score = 0
        if "files.ashx" in low:
            score += 4
        if "weekly" in low or "entertainment" in low or "guide" in low:
            score += 2
        if re.search(r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[_-]?\d", low):
            score += 3
        ranked.append((score, url))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    return ranked[0][1]


def fetch_bytes(url, ua=None, accept=None, timeout=30):
    import requests
    headers = {
        "User-Agent": ua or UA_CHROME,
        "Accept": accept or "application/pdf,application/octet-stream,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Connection": "close",
    }
    last_error = None
    try:
        response = requests.get(url, timeout=timeout, headers=headers)
        if response.status_code < 400 and response.content:
            return response.content
        last_error = RuntimeError("HTTP %s for %s" % (response.status_code, url))
    except Exception as e:
        last_error = e
    try:
        impersonated = fetch_impersonated(url, accept=accept or "application/pdf,*/*", timeout=timeout)
        if impersonated.content:
            return impersonated.content
    except Exception as e:
        if last_error:
            raise RuntimeError("PDF fetch failed (%s); impersonation also failed (%s)" % (last_error, e)) from e
        raise
    raise last_error or RuntimeError("PDF fetch failed for %s" % url)


def _bandera_pdf_week_year(text, today=None):
    today = today or today_ct()
    match = BANDERA_PDF_WEEK_RE.search(text or "")
    if match:
        return int(match.group(5)), BANDERA_PDF_MONTHS[match.group(1).lower()]
    year_m = re.search(r"\b(20\d{2})\b", text or "")
    if year_m:
        return int(year_m.group(1)), today.month
    return today.year, today.month


def _bandera_pdf_header_dates(header_row, year, start_month):
    dates = {}
    for index, cell in enumerate(header_row or []):
        text = _bandera_pdf_norm(cell)
        match = BANDERA_PDF_DAY_RE.search(text)
        if not match:
            continue
        month = BANDERA_PDF_MONTHS[match.group(1).lower()[:3] if match.group(1).lower() != "sept" else "sept"]
        day = int(match.group(2))
        cell_year = year
        if start_month == 12 and month == 1:
            cell_year = year + 1
        elif start_month == 1 and month == 12:
            cell_year = year - 1
        try:
            dates[index] = dt.date(cell_year, month, day)
        except ValueError:
            continue
    return dates


def _bandera_pdf_is_event_filler(text):
    return bool(BANDERA_PDF_EVENT_FILLER_RE.search(text or ""))


def _bandera_pdf_is_label_filler(text):
    return bool(BANDERA_PDF_LABEL_FILLER_RE.search(text or ""))


def _bandera_pdf_clean_act(act):
    text = _bandera_pdf_norm(act)
    text = BANDERA_PDF_LABEL_FILLER_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip(" -–:|,")
    return text


def parse_bandera_pdf_cell(text):
    """Split one weekly-grid cell into live-music acts, dropping bar-night filler."""
    lines = [_bandera_pdf_norm(line) for line in str(text or "").splitlines()]
    lines = [line for line in lines if line]
    events = []
    buf = []
    skip_until_time = False

    def flush(time=""):
        nonlocal buf
        act = _bandera_pdf_clean_act(" ".join(buf))
        buf = []
        if not act:
            return
        if _bandera_pdf_is_event_filler(act) or _bandera_pdf_is_label_filler(act):
            return
        events.append((act, time))

    for line in lines:
        time_match = BANDERA_PDF_TIME_RE.search(line)
        if skip_until_time:
            if time_match:
                skip_until_time = False
                buf = []
            continue
        if _bandera_pdf_is_event_filler(line):
            buf = []
            if time_match:
                skip_until_time = False
            else:
                skip_until_time = True
            continue
        if _bandera_pdf_is_label_filler(line) and not time_match:
            continue
        if time_match:
            before = _bandera_pdf_norm(line[:time_match.start()]).strip(" -–")
            after = _bandera_pdf_norm(line[time_match.end():]).strip(" -–")
            if before:
                if _bandera_pdf_is_event_filler(before):
                    buf = []
                    continue
                if not _bandera_pdf_is_label_filler(before):
                    buf.append(before)
            time = _bandera_pdf_norm(time_match.group("time")).lower().replace(" ", "")
            time = time.replace("-", "–")
            flush(time)
            if after and not _bandera_pdf_is_event_filler(after) and not _bandera_pdf_is_label_filler(after):
                buf.append(after)
            continue
        buf.append(line)
    flush("")
    return events


def _extract_bandera_pdf_tables(pdf_bytes):
    try:
        import pdfplumber
    except ImportError as e:
        raise RuntimeError("pdfplumber is required to parse the Visit Bandera weekly PDF") from e
    if not pdf_bytes or not bytes(pdf_bytes).startswith(b"%PDF"):
        raise RuntimeError("Visit Bandera weekly guide is not a PDF")
    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            if not pdf.pages:
                raise RuntimeError("Visit Bandera weekly PDF has no pages")
            page = pdf.pages[0]
            text = page.extract_text() or ""
            tables = page.extract_tables() or []
    except RuntimeError:
        raise
    except Exception as e:
        raise RuntimeError("Visit Bandera weekly PDF could not be read: %s" % e) from e
    if not tables:
        raise RuntimeError("Visit Bandera weekly PDF layout changed: no table found")
    return text, tables[0]


def parse_visit_bandera_pdf(pdf_bytes, today=None, source_url=None):
    """Parse the Visit Bandera Weekly Entertainment Guide PDF into Bandera music rows."""
    today = today or today_ct()
    source_url = source_url or VISIT_BANDERA_WEEKLY_URL
    text, table = _extract_bandera_pdf_tables(pdf_bytes)
    if not table or len(table) < 2:
        raise RuntimeError("Visit Bandera weekly PDF layout changed: empty grid")
    year, start_month = _bandera_pdf_week_year(text, today=today)
    dates = _bandera_pdf_header_dates(table[0], year, start_month)
    if len(dates) < 5:
        raise RuntimeError("Visit Bandera weekly PDF layout changed: missing day headers")
    rows = []
    seen = set()
    found_venues = set()
    for raw_row in table[1:]:
        if not raw_row:
            continue
        venue = match_visit_bandera_venue(raw_row[0] or "")
        if not venue:
            continue
        found_venues.add(venue)
        for col, day in dates.items():
            cell = raw_row[col] if col < len(raw_row) else None
            if not cell:
                continue
            for act, time in parse_bandera_pdf_cell(cell):
                key = (day.isoformat(), venue, act.lower())
                if key in seen:
                    continue
                seen.add(key)
                rows.append(event_row(
                    day.isoformat(), venue, "Bandera", "Music",
                    act, time, source_url, source_url, "",
                ))
    expected = set(VISIT_BANDERA_VENUES) | {ELEVENTH_STREET_VENUE}
    if not found_venues.intersection(expected):
        raise RuntimeError("Visit Bandera weekly PDF layout changed: target venues missing")
    return rows


def _bandera_act_tokens(act):
    text = _bandera_pdf_venue_key(act)
    return {tok for tok in text.split() if tok and tok not in BANDERA_ACT_STOPWORDS}


def eleventh_street_acts_overlap(left, right):
    a = _bandera_pdf_norm(left).lower()
    b = _bandera_pdf_norm(right).lower()
    if not a or not b:
        return False
    if a == b or a in b or b in a:
        return True
    ta, tb = _bandera_act_tokens(a), _bandera_act_tokens(b)
    if not ta or not tb:
        return False
    return bool(ta & tb) and (ta <= tb or tb <= ta or len(ta & tb) >= 2)


def _eleventh_street_direct_row(event):
    source = (event.get("source") or "").rstrip("/")
    ticket = (event.get("ticket") or "").lower()
    if source == ELEVENTH_STREET_URL.rstrip("/"):
        return True
    return "outhousetickets.com" in ticket


def eleventh_street_pdf_duplicates_direct(pdf_row, direct_rows):
    """True when a weekly-PDF 11th Street night collides with the direct schedule scraper."""
    if (pdf_row.get("venue") or "") != ELEVENTH_STREET_VENUE:
        return False
    date = pdf_row.get("date") or ""
    act = pdf_row.get("act") or ""
    same_day = [
        row for row in direct_rows
        if (row.get("venue") or "") == ELEVENTH_STREET_VENUE and (row.get("date") or "") == date
    ]
    if not same_day:
        return False
    for row in same_day:
        if eleventh_street_acts_overlap(act, row.get("act") or ""):
            return True
        ticketed = (row.get("price") or "").lower().startswith("ticket") or "outhousetickets.com" in (
            row.get("ticket") or ""
        ).lower()
        if ticketed:
            return True
    if BANDERA_PDF_GENERIC_ACT_RE.search(_bandera_pdf_norm(act)):
        return True
    return False


def merge_visit_bandera_pdf_rows(pdf_rows, existing_events):
    """Keep weekly PDF music rows, preferring direct 11th Street /event-schedule/ listings."""
    direct = [
        event for event in existing_events or []
        if (event.get("venue") or "") == ELEVENTH_STREET_VENUE and _eleventh_street_direct_row(event)
    ]
    kept = []
    skipped = []
    for row in pdf_rows or []:
        if (row.get("venue") or "") == ELEVENTH_STREET_VENUE and eleventh_street_pdf_duplicates_direct(row, direct):
            skipped.append(row)
            continue
        kept.append(row)
    return kept, skipped


def scrape_visit_bandera(today=None, html=None, pdf_bytes=None, fetch_html=None, fetch_pdf=None):
    today = today or today_ct()
    if html is None:
        getter = fetch_html or (lambda url: fetch_text(url, ua=UA_CHROME))
        html = getter(VISIT_BANDERA_WEEKLY_URL)
    pdf_url = discover_visit_bandera_pdf_url(html)
    if pdf_bytes is None:
        getter = fetch_pdf or fetch_bytes
        pdf_bytes = getter(pdf_url)
    rows = parse_visit_bandera_pdf(pdf_bytes, today=today, source_url=VISIT_BANDERA_WEEKLY_URL)
    for row in rows:
        row["ticket"] = pdf_url
        row["source"] = VISIT_BANDERA_WEEKLY_URL
    return rows


def collect_visit_bandera_pdf(prev_events, prev_health, lo, hi, now_iso, existing_events, scrape_fn=None):
    """Scrape the weekly PDF and fail soft so other collect() jobs keep running."""
    scrape_fn = scrape_fn or scrape_visit_bandera
    venues = list(VISIT_BANDERA_VENUES)
    health = {}
    collected = []
    try:
        rows = scrape_fn() or []
        rows = [row for row in rows if in_window(row, lo, hi)]
        kept, _skipped = merge_visit_bandera_pdf_rows(rows, existing_events)
        by_venue = {venue: [] for venue in venues}
        eleventh = []
        for row in kept:
            venue = row.get("venue") or ""
            if venue == ELEVENTH_STREET_VENUE:
                eleventh.append(row)
            else:
                by_venue.setdefault(venue, []).append(row)
        for venue in venues:
            vrows = by_venue.get(venue, [])
            collected.extend(vrows)
            health[venue] = health_entry("ok", len(vrows), now_iso, None)
            log("%s: %d events (live)" % (venue, len(vrows)))
        collected.extend(eleventh)
        if eleventh:
            log("11th Street Cowboy Bar weekly PDF nights: %d kept" % len(eleventh))
        return collected, health
    except Exception as e:
        log("!! Visit Bandera weekly PDF failed (%s)" % e)
        traceback.print_exc()
        for venue in venues:
            fb = [row for row in prev_events.get(venue, []) if in_window(row, lo, hi)]
            last_ok = (prev_health.get(venue) or {}).get("last_ok")
            status = "fallback" if fb else "error"
            health[venue] = health_entry(status, len(fb), last_ok, str(e)[:300])
            collected.extend(fb)
            log("   keeping %d cached rows for %s" % (len(fb), venue))
        return collected, health


def _month_starts(today, count):
    year, month = today.year, today.month
    out = []
    for _ in range(count):
        out.append((year, month))
        month += 1
        if month == 13:
            month = 1
            year += 1
    return out


def _clock_label(value):
    text = unescape(value or "").lower().replace(" ", "")
    if not text:
        return ""
    match = re.search(r"(\d{1,2})(?::(\d{2}))?(am|pm)", text)
    if not match:
        return unescape(value or "")
    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    suffix = match.group(3)
    if minute:
        return "%d:%02d%s" % (hour, minute, suffix)
    return "%d%s" % (hour, suffix)


def _https_url(url):
    href = unescape(url or "").strip()
    if href.startswith("http://"):
        return "https://" + href[len("http://"):]
    return href


def decode_holdmyticket_feed(text):
    raw = text or ""
    match = re.search(r'(?:var textdoc=|innerHTML\s*=\s*)"(.*)";', raw, re.S)
    html = match.group(1) if match else raw
    return (
        html.replace('\\"', '"')
        .replace("\\'", "'")
        .replace("\\/", "/")
        .replace("\\n", "\n")
    )


def _luckenbach_skip(title, subtitle=""):
    blob = ("%s %s" % (title or "", subtitle or "")).strip().lower()
    if not blob:
        return True
    if "cowboy service" in blob:
        return True
    if re.search(r"\bclosed\b", blob) or "closed for" in blob or "closing early" in blob:
        return True
    if "bar is open" in blob and "closed" in blob:
        return True
    return False


def _luckenbach_price(price_text, sold_out):
    if sold_out:
        return "Sold out"
    raw = unescape(price_text or "")
    if not raw:
        return "Free"
    low = raw.lower()
    if low == "free" or low.startswith("free"):
        return "Free"
    return raw


def parse_luckenbach_month(text, today=None):
    """Parse one HoldMyTicket Luckenbach month feed into calendar rows."""
    today = today or today_ct()
    html = decode_holdmyticket_feed(text)
    title_m = re.search(r"class=['\"]calTitle['\"][^>]*>([^<]+)", html, re.I)
    if not title_m:
        raise RuntimeError("Luckenbach HoldMyTicket feed missing month title")
    parts = unescape(title_m.group(1)).split()
    if len(parts) < 2 or parts[0].lower() not in LUCKENBACH_MONTHS:
        raise RuntimeError("Luckenbach HoldMyTicket feed month title unreadable")
    month = LUCKENBACH_MONTHS[parts[0].lower()]
    year = int(parts[1])
    rows = []
    seen = set()
    cells = re.findall(r"<td\b[^>]*>([\s\S]*?)</td>", html, re.I)
    for cell in cells:
        if "daysBlank" in cell or "dayNum" not in cell:
            continue
        day_m = re.search(r"class=['\"]dayNum['\"][^>]*>(\d{1,2})", cell, re.I)
        if not day_m:
            continue
        try:
            day = dt.date(year, month, int(day_m.group(1)))
        except ValueError:
            continue
        for block in re.split(r"<div class=['\"]eventTitle['\"]>", cell, flags=re.I)[1:]:
            name_m = re.search(r"class=['\"]event_name['\"][^>]*>([\s\S]*?)</div>", block, re.I)
            if not name_m:
                continue
            title = unescape(re.sub(r"<[^>]+>", " ", name_m.group(1)))
            sub_m = re.search(r"class=['\"]event_name_sec['\"][^>]*>([\s\S]*?)</div>", block, re.I)
            subtitle = unescape(re.sub(r"<[^>]+>", " ", sub_m.group(1))) if sub_m else ""
            if _luckenbach_skip(title, subtitle):
                continue
            time_m = re.search(r"class=['\"]event-time['\"][^>]*>([\s\S]*?)</div>", block, re.I)
            price_m = re.search(r"class=['\"]price['\"][^>]*>([\s\S]*?)</div>", block, re.I)
            href_m = re.search(r"class=['\"]more-btn['\"][^>]*href=['\"]([^'\"]+)", block, re.I)
            sold_out = bool(re.search(r"sold\s*out", block, re.I))
            ticket = _https_url(href_m.group(1) if href_m else "") or LUCKENBACH_CALENDAR
            event_id = ticket.rstrip("/").rsplit("/", 1)[-1]
            key = event_id or (day.isoformat(), title.lower())
            if key in seen:
                continue
            seen.add(key)
            act = title
            description = subtitle
            rows.append(event_row(
                day.isoformat(), LUCKENBACH_VENUE, LUCKENBACH_AREA, "Music",
                act, _clock_label(time_m.group(1) if time_m else ""),
                ticket, LUCKENBACH_CALENDAR, _luckenbach_price(price_m.group(1) if price_m else "", sold_out),
            ))
            rows[-1]["description"] = description
            rows[-1]["source_id"] = event_id
    return rows


def scrape_luckenbach(today=None, getter=None):
    today = today or today_ct()
    getter = getter or (lambda url, **kw: fetch_text(url, ua=UA_CHROME, **kw))
    rows = []
    seen = set()
    errors = []
    fetched = 0
    for year, month in _month_starts(today, 4):
        url = "%s&currM=%d&currY=%d" % (LUCKENBACH_FEED, month, year)
        try:
            text = getter(url)
            fetched += 1
        except Exception as e:
            errors.append("%s-%s: %s" % (year, month, e))
            log("Luckenbach month %s-%s failed (%s)" % (year, month, e))
            continue
        for row in parse_luckenbach_month(text, today=today):
            key = row.get("source_id") or (row["date"], row["act"].lower(), row.get("time") or "")
            if key in seen:
                continue
            seen.add(key)
            row.pop("source_id", None)
            rows.append(row)
    if not fetched:
        raise RuntimeError("Luckenbach HoldMyTicket feed failed: %s" % "; ".join(errors)[:280])
    return rows


def parse_hondos_month(payload, today=None):
    today = today or today_ct()
    if isinstance(payload, str):
        payload = json.loads(payload)
    if not isinstance(payload, list):
        raise RuntimeError("Hondo's on Main feed was not a JSON list")
    rows = []
    seen = set()
    for item in payload:
        if not isinstance(item, dict):
            continue
        title = unescape(item.get("title") or "")
        if not title or re.search(r"\bclosed\b", title, re.I):
            continue
        start_ms = ((item.get("structuredContent") or {}).get("startDate"))
        try:
            start = dt.datetime.fromtimestamp(int(start_ms) / 1000, CT)
        except Exception:
            continue
        if start.date() < today:
            continue
        path = item.get("fullUrl") or ""
        ticket = urljoin("https://www.hondosonmain.com/", path) if path else HONDOS_CALENDAR
        key = (start.date().isoformat(), title.lower())
        if key in seen:
            continue
        seen.add(key)
        rows.append(event_row(
            start.strftime("%Y-%m-%d"), HONDOS_VENUE, HONDOS_AREA, "Music",
            title, start.strftime("%-I:%M%p").lower().replace(":00", ""),
            ticket, HONDOS_CALENDAR, "",
        ))
    return rows


def scrape_hondos(today=None, getter=None):
    today = today or today_ct()
    getter = getter or (lambda url, **kw: fetch(url, ua=UA_CHROME, accept="application/json,*/*", **kw))
    rows = []
    seen = set()
    fetched = 0
    errors = []
    for year, month in _month_starts(today, 3):
        url = "%s?month=%d-%d&collectionId=%s" % (HONDOS_FEED, month, year, HONDOS_COLLECTION)
        try:
            response = getter(url)
            payload = response.json() if hasattr(response, "json") else response
            fetched += 1
        except Exception as e:
            errors.append("%s-%s: %s" % (year, month, e))
            log("Hondo's month %s-%s failed (%s)" % (year, month, e))
            continue
        for row in parse_hondos_month(payload, today=today):
            key = (row["date"], row["act"].lower())
            if key in seen:
                continue
            seen.add(key)
            rows.append(row)
    if not fetched:
        raise RuntimeError("Hondo's on Main feed failed: %s" % "; ".join(errors)[:280])
    return rows


def _crossroads_skip(title):
    low = (title or "").strip().lower()
    if not low:
        return True
    if "friends" in low and "family" in low:
        return True
    if "closed" in low:
        return True
    return False


def parse_crossroads(payload, today=None):
    today = today or today_ct()
    if isinstance(payload, str):
        payload = json.loads(payload)
    if not isinstance(payload, list):
        raise RuntimeError("Crossroads Saloon feed was not a JSON list")
    rows = []
    seen = set()
    for item in payload:
        if not isinstance(item, dict):
            continue
        title = unescape(item.get("title") or "")
        if _crossroads_skip(title):
            continue
        start_s = item.get("start") or ""
        try:
            start = to_ct(dt.datetime.fromisoformat(start_s.replace("Z", "+00:00")))
        except Exception:
            continue
        if start.date() < today:
            continue
        ticket = _https_url(item.get("url") or "") or CROSSROADS_CALENDAR
        key = (start.date().isoformat(), title.lower(), start.strftime("%H:%M"))
        if key in seen:
            continue
        seen.add(key)
        rows.append(event_row(
            start.strftime("%Y-%m-%d"), CROSSROADS_VENUE, CROSSROADS_AREA, "Music",
            title, start.strftime("%-I:%M%p").lower().replace(":00", ""),
            ticket, CROSSROADS_CALENDAR, "",
        ))
    return rows


def scrape_crossroads(today=None, getter=None):
    today = today or today_ct()
    end = today + dt.timedelta(days=HORIZON_DAYS)
    url = (
        "%s?start=%sT00:00:00Z&end=%sT00:00:00-01Z&include_recurrences=true"
        % (CROSSROADS_FEED, today.isoformat(), end.isoformat())
    )
    getter = getter or (lambda u, **kw: fetch(u, ua=UA_CHROME, accept="application/json,*/*", **kw))
    response = getter(url)
    payload = response.json() if hasattr(response, "json") else response
    return parse_crossroads(payload, today=today)


def _walk_wix_events(node, out):
    if isinstance(node, dict):
        scheduling = node.get("scheduling")
        if isinstance(scheduling, dict) and node.get("title") and isinstance(scheduling.get("config"), dict):
            out.append(node)
        for value in node.values():
            _walk_wix_events(value, out)
    elif isinstance(node, list):
        for value in node:
            _walk_wix_events(value, out)


def parse_wix_events(html, *, venue, area, source, today=None, ticket_for=None, category_for=None):
    today = today or today_ct()
    found = []
    for block in re.findall(r'<script[^>]*type=["\']application/json["\'][^>]*>([\s\S]*?)</script>', html or "", re.I):
        try:
            data = json.loads(block)
        except Exception:
            continue
        _walk_wix_events(data, found)
    if not found:
        raise RuntimeError("%s page missing Wix event JSON" % venue)
    rows = []
    seen = set()
    for item in found:
        title = unescape(item.get("title") or "")
        if not title:
            continue
        start_s = (((item.get("scheduling") or {}).get("config") or {}).get("startDate")) or ""
        try:
            start = to_ct(dt.datetime.fromisoformat(start_s.replace("Z", "+00:00")))
        except Exception:
            continue
        if start.date() < today:
            continue
        slug = item.get("slug") or item.get("id") or title
        if slug in seen:
            continue
        seen.add(slug)
        ticket = ""
        if ticket_for:
            ticket = ticket_for(item) or ""
        if not ticket:
            registration = item.get("registration") or {}
            external = registration.get("external") if isinstance(registration, dict) else None
            if isinstance(external, dict):
                ticket = _https_url(external.get("registration") or "")
        ticket = ticket or source
        category = category_for(title) if category_for else "Music"
        rows.append(event_row(
            start.strftime("%Y-%m-%d"), venue, area, category,
            title, start.strftime("%-I:%M%p").lower().replace(":00", ""),
            ticket, source, "Ticketed" if ticket and ticket != source else "",
        ))
    rows.sort(key=lambda row: (row["date"], row["time"], row["act"]))
    return rows


def _rockbox_ticket(item):
    registration = item.get("registration") or {}
    external = registration.get("external") if isinstance(registration, dict) else None
    if isinstance(external, dict):
        return _https_url(external.get("registration") or "")
    return ""


def _rockbox_category(title):
    return "Theater/Arts" if "comedy" in (title or "").lower() else "Music"


def parse_rockbox(html, today=None):
    return parse_wix_events(
        html, venue=ROCKBOX_VENUE, area=ROCKBOX_AREA, source=ROCKBOX_CALENDAR,
        today=today, ticket_for=_rockbox_ticket, category_for=_rockbox_category,
    )


def scrape_rockbox(today=None, html=None):
    html = html if html is not None else fetch_text(ROCKBOX_CALENDAR, ua=UA_CHROME)
    return parse_rockbox(html, today=today)


def _hilltop_ticket(item):
    slug = (item.get("slug") or "").strip()
    if slug:
        return "https://www.hilltopcafe.com/event-details/%s" % slug
    return HILLTOP_CALENDAR


def parse_hilltop(html, today=None):
    return parse_wix_events(
        html, venue=HILLTOP_VENUE, area=HILLTOP_AREA, source=HILLTOP_CALENDAR,
        today=today, ticket_for=_hilltop_ticket,
    )


def scrape_hilltop(today=None, html=None):
    html = html if html is not None else fetch_text(HILLTOP_CALENDAR, ua=UA_CHROME)
    return parse_hilltop(html, today=today)


def scrape_altstadt(today=None, getter=None):
    return scrape_tribe_rest(ALTSTADT_CFG, getter=getter, today=today)


def _albert_year(month, day, today):
    try:
        candidate = dt.date(today.year, month, day)
    except ValueError:
        return None
    if candidate < today - dt.timedelta(days=60):
        try:
            return dt.date(today.year + 1, month, day)
        except ValueError:
            return None
    return candidate


def _albert_time(label):
    text = unescape(label or "")
    match = re.search(r"(\d{1,2}(?::\d{2})?\s*(?:am|pm))", text, re.I)
    if not match:
        return ""
    return _clock_label(match.group(1))


def parse_albert(html, today=None):
    today = today or today_ct()
    rows = []
    seen = set()
    items = re.findall(r'<li[^>]*class="[^"]*grid__item[^"]*"[^>]*>([\s\S]*?)</li>', html or "", re.I)
    if not items:
        items = re.split(r'<li[^>]*grid__item', html or "", flags=re.I)[1:]
    for item in items:
        head = item[:500].lower()
        if "past-event" in head or "past-event" in item[:800].lower():
            continue
        month_m = re.search(r'OL_custom_date_month">\s*([^<]+)', item, re.I)
        day_m = re.search(r'OL_custom_date_day">\s*([^<]+)', item, re.I)
        info_m = re.search(r'OL_custom_date_info">([^<]+)', item, re.I)
        link_m = re.search(
            r'card__heading[\s\S]*?<a[^>]*href="(/products/[^"]+)"[^>]*>([\s\S]*?)</a>',
            item, re.I,
        )
        if not month_m or not day_m or not link_m:
            continue
        month = ALBERT_MONTHS.get(month_m.group(1).strip().lower())
        try:
            day = int(re.sub(r"\D+", "", day_m.group(1)))
        except ValueError:
            continue
        if not month:
            continue
        date = _albert_year(month, day, today)
        if not date or date < today:
            continue
        title = unescape(re.sub(r"<[^>]+>", " ", link_m.group(2)))
        if not title or re.search(r"\bclosed\b", title, re.I):
            continue
        href = urljoin("https://alberttexas.com/", link_m.group(1))
        btn_m = re.search(r'custom_plist_buy_button[^"]*"[^>]*>([^<]+)', item, re.I)
        label = unescape(btn_m.group(1) if btn_m else "")
        price = ""
        if re.search(r"sold\s*out", item, re.I):
            price = "Sold out"
        elif label.lower().startswith("free"):
            price = "Free"
        elif "buy ticket" in label.lower():
            price = "Ticketed"
        key = (date.isoformat(), title.lower())
        if key in seen:
            continue
        seen.add(key)
        rows.append(event_row(
            date.isoformat(), ALBERT_VENUE, ALBERT_AREA, "Music",
            title, _albert_time(info_m.group(1) if info_m else ""),
            href, ALBERT_CALENDAR, price,
        ))
    return rows


def scrape_albert(today=None, html=None):
    html = html if html is not None else fetch_text(ALBERT_CALENDAR, ua=UA_CHROME)
    if "product-grid" not in (html or "") and "grid__item" not in (html or ""):
        raise RuntimeError("Albert Dance Hall live-music page missing event cards")
    return parse_albert(html, today=today)


def infer_josabis_date(month, day, today=None):
    """Return the next occurrence of month/day on or after today in America/Chicago."""
    today = today or today_ct()
    try:
        candidate = dt.date(today.year, int(month), int(day))
    except ValueError:
        return None
    if candidate < today:
        try:
            candidate = dt.date(today.year + 1, int(month), int(day))
        except ValueError:
            return None
    return candidate


def _josabis_clock(hour, minute, ampm):
    if hour is None or not ampm:
        return ""
    hour = int(hour)
    minute = int(minute or 0)
    stamp = "%d:%02d%s" % (hour, minute, ampm.lower())
    return stamp.replace(":00", "")


def _josabis_month(token):
    return JOSABIS_MONTHS.get((token or "").strip().lower())


def _josabis_category(title, description=""):
    blob = "%s %s" % (title or "", description or "")
    if JOSABIS_COMMUNITY_RE.search(blob):
        return "Community"
    return "Music"


def _josabis_looks_like_act(line):
    text = (line or "").strip()
    if not text:
        return False
    if "(" in text or ")" in text:
        return True
    words = text.split()
    return len(words) >= 2 and len(text) > 12


def _josabis_is_card_line(text):
    letters = [ch for ch in (text or "") if ch.isalpha()]
    if not letters:
        return False
    upper_ratio = sum(ch.isupper() for ch in letters) / len(letters)
    return upper_ratio >= 0.8


def _josabis_card_lines(pending):
    lines = []
    for text in pending or []:
        if JOSABIS_DATE_RE.search(text) or re.search(r"\bdoors\b", text, re.I):
            continue
        if not _josabis_is_card_line(text):
            lines = []
            continue
        lines.append(text)
    return lines


def _josabis_split_card(lines):
    cleaned = [unescape(line) for line in lines if unescape(line)]
    if not cleaned:
        return "", ""
    title = cleaned[0]
    rest = cleaned[1:]
    if rest and not any(_josabis_looks_like_act(line) for line in rest):
        title = " ".join(cleaned)
        rest = []
    return title, "; ".join(rest)


def _josabis_event_url(href):
    url = _https_url(href)
    if url.startswith("https://") or url.startswith("http://"):
        return url
    return JOSABIS_URL.rstrip("/")


def _josabis_row(date, title, description, time, ticket, category=None):
    category = category or _josabis_category(title, description)
    row = event_row(
        date, JOSABIS_VENUE, JOSABIS_AREA, category,
        title, time or "", ticket or JOSABIS_URL.rstrip("/"), JOSABIS_URL, "",
    )
    if description:
        row["description"] = description
    return row


def parse_josabis_homepage(html, today=None):
    """Parse Josabi's Pixieset homepage show cards into calendar rows."""
    today = today or today_ct()
    raw = html or ""
    if looks_like_challenge(200, raw):
        raise RuntimeError("Josabi's homepage blocked by bot challenge")
    if "josabi" not in raw.lower():
        raise RuntimeError("Josabi's homepage missing venue markup")
    try:
        from bs4 import BeautifulSoup
    except ImportError as e:
        raise RuntimeError("beautifulsoup4 is required to parse Josabi's homepage") from e

    soup = BeautifulSoup(raw, "html.parser")
    items = []
    for el in soup.find_all(["p", "h2", "h3", "h4", "a"]):
        if el.name == "a":
            href = (el.get("href") or "").strip()
            label = unescape(el.get_text(" ", strip=True))
            low_href = href.lower()
            if href and (
                "ticket" in label.lower()
                or "stubtree" in low_href
                or "showdetail" in low_href
            ):
                items.append(("link", href))
            continue
        if el.find_parent("a"):
            continue
        text = unescape(el.get_text(" ", strip=True))
        if text:
            items.append(("text", text))

    cards = []
    pending = []
    current = None
    for kind, value in items:
        if kind == "text" and JOSABIS_DATE_RE.search(value):
            current = {"lines": _josabis_card_lines(pending), "date_line": value, "link": ""}
            cards.append(current)
            pending = []
            continue
        if kind == "text" and current and re.search(r"\bdoors\b", value, re.I):
            continue
        if kind == "link" and current and not current.get("link"):
            current["link"] = value
            current = None
            pending = []
            continue
        if kind == "text":
            pending.append(value)
            if current:
                current = None

    rows = []
    seen = set()
    for card in cards:
        match = JOSABIS_DATE_RE.search(card["date_line"])
        if not match:
            continue
        month = _josabis_month(match.group(1))
        day = int(match.group(2))
        if not month:
            continue
        when = infer_josabis_date(month, day, today=today)
        if not when or when < today:
            continue
        title, description = _josabis_split_card(card.get("lines") or [])
        if not title:
            continue
        time = _josabis_clock(match.group(3), match.group(4), match.group(5))
        ticket = _josabis_event_url(card.get("link") or "")
        key = when.isoformat()
        if key in seen:
            continue
        seen.add(key)
        rows.append(_josabis_row(when.isoformat(), title, description, time, ticket))
    return rows


def load_josabis_seed(today=None, path=None):
    """Load the committed 2027 Josabi's series. Times stay blank unless present."""
    today = today or today_ct()
    seed_path = pathlib.Path(path) if path else JOSABIS_SEED_PATH
    if not seed_path.exists():
        return []
    payload = json.loads(seed_path.read_text(encoding="utf-8"))
    rows = []
    for item in payload.get("events") or []:
        date = (item.get("date") or "")[:10]
        if not date or date < today.isoformat():
            continue
        title = unescape(item.get("title") or "")
        if not title:
            continue
        acts = [unescape(act) for act in (item.get("acts") or []) if unescape(act)]
        description = unescape(item.get("description") or "")
        if acts:
            act_text = "; ".join(acts)
            description = ("%s %s" % (description, act_text)).strip() if description else act_text
        # Poster has no showtimes. Never invent a clock from the seed file.
        time = ""
        ticket = item.get("ticket") or item.get("event_url") or JOSABIS_URL.rstrip("/")
        category = item.get("category") or _josabis_category(title, description)
        rows.append(_josabis_row(date, title, description, time, ticket, category=category))
    return rows


def _josabis_description_has_acts(description, seed_description):
    scrape_desc = (description or "").lower()
    seed_desc = (seed_description or "").lower()
    if not seed_desc:
        return True
    if not scrape_desc:
        return False
    tokens = [part.strip() for part in re.split(r"[;/,]| and ", seed_desc) if part.strip()]
    hits = 0
    for token in tokens:
        key = re.sub(r"\([^)]*\)", "", token).strip()
        if key and key in scrape_desc:
            hits += 1
    return hits >= max(1, (len(tokens) + 1) // 2)


def merge_josabis(scraped, seed, today=None):
    """Dedupe seed vs scrape by date. Scrape wins title/time/link; keep seed acts if needed."""
    today = today or today_ct()
    by_date = {}
    for row in seed or []:
        date = row.get("date") or ""
        if date and date >= today.isoformat():
            by_date[date] = dict(row)
    for row in scraped or []:
        date = row.get("date") or ""
        if not date or date < today.isoformat():
            continue
        winner = dict(row)
        prior = by_date.get(date)
        if prior:
            seed_desc = prior.get("description") or ""
            scrape_desc = winner.get("description") or ""
            if seed_desc and not _josabis_description_has_acts(scrape_desc, seed_desc):
                winner["description"] = (
                    ("%s %s" % (scrape_desc, seed_desc)).strip() if scrape_desc else seed_desc
                )
            if not winner.get("category") and prior.get("category"):
                winner["category"] = prior["category"]
            if prior.get("category") == "Community":
                winner["category"] = "Community"
        by_date[date] = winner
    return [by_date[date] for date in sorted(by_date)]


def fetch_josabis_homepage():
    try:
        return fetch_text(JOSABIS_URL, ua=UA_CHROME)
    except Exception:
        return fetch_impersonated(JOSABIS_URL).text


def fetch_josabis_live_music():
    try:
        return fetch_text(JOSABIS_LIVE_URL, ua=UA_CHROME)
    except Exception:
        return fetch_impersonated(JOSABIS_LIVE_URL).text


def _merge_josabis_scrapes(pages, today=None):
    today = today or today_ct()
    by_date = {}
    for page in pages or []:
        if not page:
            continue
        for row in parse_josabis_homepage(page, today=today):
            date = row.get("date") or ""
            prior = by_date.get(date)
            if prior is None:
                by_date[date] = row
                continue
            winner = dict(row if (row.get("time") and not prior.get("time")) else prior)
            other = prior if winner is row else row
            if not winner.get("time") and other.get("time"):
                winner["time"] = other["time"]
            if (not winner.get("ticket") or winner.get("ticket") == JOSABIS_URL.rstrip("/")) and other.get("ticket"):
                winner["ticket"] = other["ticket"]
            if not winner.get("description") and other.get("description"):
                winner["description"] = other["description"]
            by_date[date] = winner
    return [by_date[date] for date in sorted(by_date)]


def scrape_josabis(today=None, html=None, live_html=None):
    today = today or today_ct()
    pages = []
    if html is not None:
        pages.append(html)
    else:
        pages.append(fetch_josabis_homepage())
        try:
            pages.append(fetch_josabis_live_music())
        except Exception:
            pass
    if live_html is not None:
        pages.append(live_html)
    scraped = _merge_josabis_scrapes(pages, today=today)
    seed = load_josabis_seed(today=today)
    return merge_josabis(scraped, seed, today=today)


BARONS_LINE_RE = re.compile(
    r"\b(?P<weekday>mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:rs(?:day)?)?|"
    r"fri(?:day)?|sat(?:urday)?|sun(?:day)?)\s+"
    r"(?P<month>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
    r"\s+(?P<day>\d{1,2})\s*:\s*(?P<rest>.+)$",
    re.I,
)
BARONS_TIME_RE = re.compile(r"\b(\d{1,2}(?::\d{2})?\s*(?:am|pm))\b", re.I)
BARONS_RANGE_RE = re.compile(
    r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*[-–—]\s*"
    r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b",
    re.I,
)
BARONS_COVER_RE = re.compile(r"cover(?:\s+charge)?\s*\$?\s*(\d+(?:\.\d{2})?)", re.I)


def _html_plain_text(html):
    text = re.sub(r"(?i)<br\s*/?>", "\n", html or "")
    text = re.sub(r"(?i)</(?:p|div|li|h\d|tr)>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = htmlmod.unescape(text)
    return re.sub(r"[ \t]+", " ", text)


def _html_text_lines(html):
    return [re.sub(r"\s+", " ", line).strip() for line in _html_plain_text(html).splitlines() if line.strip()]


def _infer_month_day(month, day, today, weekday=None):
    try:
        candidate = dt.date(today.year, int(month), int(day))
    except ValueError:
        return None
    if weekday is not None and candidate.weekday() != weekday:
        if candidate >= today - dt.timedelta(days=21):
            return None
    if candidate < today - dt.timedelta(days=21):
        try:
            rolled = dt.date(today.year + 1, int(month), int(day))
        except ValueError:
            return None
        if weekday is not None and rolled.weekday() != weekday:
            return None
        return rolled
    if weekday is not None and candidate.weekday() != weekday:
        return None
    return candidate


def _barons_act(label):
    text = unescape(label or "")
    text = re.sub(r"^special(?:\s+show)?\s*:\s*", "", text, flags=re.I)
    presenting = re.search(
        r"presenting\s+(.+?)(?:\s+at\s+the\s+singer|\s+at\s+the\s+songwriter|$)",
        text, re.I,
    )
    if presenting:
        text = presenting.group(1)
    text = BARONS_COVER_RE.sub("", text)
    text = re.sub(r"\s*/\s*$", "", text)
    text = BARONS_RANGE_RE.sub("", text)
    text = BARONS_TIME_RE.sub("", text)
    text = re.split(r"\s*:\s*", text, maxsplit=1)[0]
    text = re.sub(
        r"\s+(?:on\s+jazz\s+piano|blues\s+solo|solo)\s*$",
        "", text, flags=re.I,
    )
    return unescape(text).strip(" ./")


def _barons_time(label):
    text = label or ""
    range_match = BARONS_RANGE_RE.search(text)
    if range_match:
        hour = int(range_match.group(1))
        minute = int(range_match.group(2) or 0)
        start_suffix = (range_match.group(3) or "").lower()
        end_hour = int(range_match.group(4))
        end_suffix = (range_match.group(6) or "").lower()
        suffix = start_suffix or end_suffix
        # "11 - 2pm" starts in the morning and ends after noon.
        if not start_suffix and end_suffix == "pm" and hour > end_hour:
            suffix = "am"
        # "9 - 1am" starts in the evening and ends after midnight.
        elif not start_suffix and end_suffix == "am" and hour > end_hour:
            suffix = "pm"
        if suffix:
            stamp = "%d:%02d%s" % (hour, minute, suffix) if minute else "%d%s" % (hour, suffix)
            return _clock_label(stamp)
    match = BARONS_TIME_RE.search(text)
    if match:
        return _clock_label(match.group(1))
    return BARONS_DEFAULT_TIME


def _barons_price(label):
    cover = BARONS_COVER_RE.search(label or "")
    if cover:
        amount = cover.group(1)
        return "$%s" % amount.rstrip("0").rstrip(".") if "." in amount else "$%s" % amount
    if re.search(r"\bno\s+cover\b", label or "", re.I):
        return "Free"
    return "Free"


def parse_barons_creekside(html, today=None):
    """Parse The Club at Barons CreekSide Thursday-Saturday lineup."""
    today = today or today_ct()
    rows = []
    seen = set()
    blob = html or ""
    if "barons" not in blob.lower() and "the club" not in blob.lower():
        return rows
    plain = re.sub(r"\s+", " ", _html_plain_text(blob))
    scan_re = re.compile(
        r"\b(?P<weekday>mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:rs(?:day)?)?|"
        r"fri(?:day)?|sat(?:urday)?|sun(?:day)?)\s+"
        r"(?P<month>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|"
        r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
        r"\s+(\d{1,2})\s*:\s*",
        re.I,
    )
    starts = list(scan_re.finditer(plain))
    chunks = []
    for idx, match in enumerate(starts):
        end = starts[idx + 1].start() if idx + 1 < len(starts) else len(plain)
        rest = plain[match.end():end].strip()
        rest = re.split(
            r"\b(?:Recent Posts|Christmas parade|Book your The Club|Open Thu/Fri/Sat)\b",
            rest, maxsplit=1, flags=re.I,
        )[0].strip()
        chunks.append((match, rest))
    if not chunks:
        for line in _html_text_lines(blob):
            match = BARONS_LINE_RE.search(line)
            if match:
                chunks.append((match, match.group("rest").strip()))
    for match, rest in chunks:
        line = "%s %s" % (match.group(0), rest)
        if re.search(r"sold\s*out", line, re.I):
            continue
        month = MONTH_NAME_TO_NUM.get((match.group("month") or "").strip().lower())
        day = int(match.group("day") if "day" in match.groupdict() else match.group(3))
        weekday = BARONS_WEEKDAYS.get((match.groupdict().get("weekday") or "").strip().lower())
        if weekday is None:
            weekday_token = re.match(
                r"(mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:rs(?:day)?)?|"
                r"fri(?:day)?|sat(?:urday)?|sun(?:day)?)",
                match.group(0), re.I,
            )
            weekday = BARONS_WEEKDAYS.get((weekday_token.group(1) if weekday_token else "").lower())
        if not month or not rest:
            continue
        date = _infer_month_day(month, day, today, weekday=weekday)
        if not date or date < today:
            continue
        act = _barons_act(rest)
        if not act or re.search(r"\b(?:closed|private)\b", act, re.I):
            continue
        key = (date.isoformat(), act.lower())
        if key in seen:
            continue
        seen.add(key)
        rows.append(event_row(
            date.isoformat(), BARONS_VENUE, BARONS_AREA, "Music",
            act, _barons_time(rest), BARONS_CALENDAR, BARONS_CALENDAR,
            _barons_price(rest),
        ))
    return rows


def _stored_future_rows(venue, stored=None, today=None):
    today = today or today_ct()
    if stored is None:
        previous, _health = load_previous()
        stored = previous.get(venue) or []
    return [row for row in stored if (row.get("date") or "") >= today.isoformat()]


def _guard_scrape_result(venue, rows, stored=None, today=None, only_general=False):
    today = today or today_ct()
    stored_count = len(_stored_future_rows(venue, stored=stored, today=today))
    count = len(rows or [])
    if count == 0:
        log("warning: %s shrink guard tripped (empty result; stored future %d)" % (venue, stored_count))
        raise RuntimeError("%s scrape returned no events" % venue)
    if only_general and stored_count > count:
        log(
            "warning: %s shrink guard tripped (general live-music page only: %d < stored %d)"
            % (venue, count, stored_count)
        )
        raise RuntimeError("%s scrape kept only the partial live-music page" % venue)
    if stored_count and count < (stored_count * 0.5):
        log(
            "warning: %s shrink guard tripped (%d events < 50%% of stored future %d)"
            % (venue, count, stored_count)
        )
        raise RuntimeError("%s scrape shrank below half of stored events" % venue)
    return rows


def scrape_barons_creekside(today=None, html=None, getter=None, stored=None):
    today = today or today_ct()
    if html is None:
        try:
            if getter:
                response = getter(BARONS_CALENDAR)
                html = response.text if hasattr(response, "text") else str(response)
            else:
                html = fetch_polite(BARONS_CALENDAR, ua=UA_HCB).text
        except Exception as e:
            log("warning: %s fetch failed (%s)" % (BARONS_VENUE, e))
            raise
    if not (html or "").strip():
        raise RuntimeError("%s returned an empty page" % BARONS_VENUE)
    low = html.lower()
    if "barons" not in low and "the club" not in low:
        raise RuntimeError("%s page markup changed" % BARONS_VENUE)
    rows = parse_barons_creekside(html, today=today)
    if not rows and not re.search(
        r"\b(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\s+"
        r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2}\s*:",
        html, re.I,
    ):
        raise RuntimeError("%s lineup markup missing" % BARONS_VENUE)
    _guard_scrape_result(BARONS_VENUE, rows, stored=stored, today=today)
    return rows


def is_dobbs_venue_name(value):
    return bool(DOBBS_VENUE_RE.search(unescape(value or "")))


def dobbs_performer(title):
    text = unescape(title or "")
    text = re.sub(r"\s+at\s+salvador\s+dobbs\b.*$", "", text, flags=re.I)
    text = re.sub(r"^live\s+music\s+with\s+", "", text, flags=re.I)
    text = re.sub(r"\s+live$", "", text, flags=re.I)
    text = re.sub(
        r"\s+(?:january|february|march|april|may|june|july|august|"
        r"september|october|november|december)\s+residency$",
        "", text, flags=re.I,
    )
    return text.strip(" -")


def _dobbs_is_filler(title, categories=None):
    blob = " ".join([title or ""] + [str(c) for c in (categories or [])])
    if DOBBS_FILLER_RE.search(blob):
        return True
    if catalog.SPOTLIGHT_FILLER_RE.search(blob):
        return True
    return False


def _dobbs_looks_like_performer(title):
    act = dobbs_performer(title)
    if not act or _dobbs_is_filler(act):
        return False
    if re.search(r"\b(?:night|party|special|tuesday|wednesday|thursday)\b", act, re.I):
        if not re.search(r"\b(?:band|duo|trio|residency|live)\b", act, re.I):
            return False
    return bool(re.search(r"[A-Za-z]", act))


def _dobbs_is_music(title, categories=None, location="", venue_scoped=False):
    if _dobbs_is_filler(title, categories):
        return False
    if venue_scoped:
        return _dobbs_looks_like_performer(title) or bool(dobbs_performer(title))
    cats = " ".join(str(c) for c in (categories or [])).lower()
    title_l = (title or "").lower()
    if "music" in cats:
        return _dobbs_looks_like_performer(title)
    return any(hint in title_l for hint in (
        "live music", "residency", "band", "duo", "trio", "concert",
    )) and _dobbs_looks_like_performer(title)


def _dobbs_row(date, act, time, ticket, source, price=""):
    return event_row(date, DOBBS_VENUE, DOBBS_AREA, "Music", act, time, ticket, source, price)


def _dobbs_performer_key(act):
    performer = dobbs_performer(act) or act
    return catalog.normalize_artist_name(performer) or performer.lower()


def dedupe_dobbs_rows(rows, existing=None):
    """Drop same-venue/date/performer repeats, including older full-title listings."""
    seen = set()
    for row in existing or []:
        if (row.get("venue") or "") != DOBBS_VENUE:
            continue
        key = (row.get("date") or "", _dobbs_performer_key(row.get("act") or ""))
        if key[0] and key[1]:
            seen.add(key)
    kept = []
    for row in rows or []:
        key = (row.get("date") or "", _dobbs_performer_key(row.get("act") or ""))
        if not key[0] or not key[1] or key in seen:
            continue
        seen.add(key)
        kept.append(row)
    return kept


def dedupe_dobbs_events(events):
    """Collapse Salvador DOBBS rows that name the same performer on the same date."""
    others = [event for event in events if (event.get("venue") or "") != DOBBS_VENUE]
    dobbs = [event for event in events if (event.get("venue") or "") == DOBBS_VENUE]
    kept = []
    for row in dobbs:
        match_idx = None
        key = (row.get("date") or "", _dobbs_performer_key(row.get("act") or ""))
        for idx, existing in enumerate(kept):
            existing_key = (existing.get("date") or "", _dobbs_performer_key(existing.get("act") or ""))
            if key == existing_key:
                match_idx = idx
                break
        if match_idx is None:
            kept.append(row)
            continue
        current = kept[match_idx]
        if catalog.event_richness(row) > catalog.event_richness(current):
            kept[match_idx] = catalog.merge_duplicate_events(row, current)
        else:
            kept[match_idx] = catalog.merge_duplicate_events(current, row)
    return others + kept


def parse_dobbs_tribe(payload, today=None):
    today = today or today_ct()
    if isinstance(payload, str):
        payload = json.loads(payload)
    events = payload.get("events") if isinstance(payload, dict) else payload
    if not isinstance(events, list):
        raise RuntimeError("Salvador DOBBS Tribe REST payload missing events")
    rows = []
    seen = set()
    for item in events:
        if not isinstance(item, dict):
            continue
        title = unescape(item.get("title") or "")
        venue_info = item.get("venue") or {}
        location = ""
        if isinstance(venue_info, dict):
            location = unescape(venue_info.get("venue") or venue_info.get("address") or "")
        elif venue_info:
            location = unescape(venue_info)
        venue_id = ""
        if isinstance(venue_info, dict):
            venue_id = str(venue_info.get("id") or "")
        if venue_id and venue_id != DOBBS_TRIBE_VENUE_ID:
            continue
        if not is_dobbs_venue_name(location):
            continue
        cats = []
        for cat in item.get("categories") or []:
            cats.append(unescape(cat.get("name") if isinstance(cat, dict) else cat))
        if not title or not _dobbs_is_music(title, cats, location, venue_scoped=True):
            continue
        start_s = item.get("start_date") or ""
        try:
            start = to_ct(dt.datetime.fromisoformat(start_s.replace(" ", "T")))
        except Exception:
            continue
        if start.date() < today:
            continue
        act = dobbs_performer(title)
        if not act:
            continue
        time = "All day" if item.get("all_day") else start.strftime("%-I:%M%p").lower().replace(":00", "")
        cost = unescape(item.get("cost") or "")
        price = ""
        if cost:
            price = "Free" if cost.lower() in ("free", "$0", "$0.00", "0") else cost
        key = (start.strftime("%Y-%m-%d"), _dobbs_performer_key(act))
        if key in seen:
            continue
        seen.add(key)
        rows.append(_dobbs_row(
            start.strftime("%Y-%m-%d"), act, time,
            item.get("url") or DOBBS_VENUE_PAGE, DOBBS_VENUE_PAGE, price,
        ))
    return rows


def parse_dobbs_ical(text, today=None, venue_scoped=False):
    today = today or today_ct()
    rows = []
    seen = set()
    for ev in parse_ical(text):
        title = ev.get("summary") or ""
        location = ev.get("location") or ""
        if not is_dobbs_venue_name(location):
            continue
        if not _dobbs_is_music(
            title, ev.get("categories") or [], location, venue_scoped=venue_scoped,
        ):
            continue
        start = ev.get("start")
        if not start or start.date() < today:
            continue
        act = dobbs_performer(title)
        if not act:
            continue
        key = (start.strftime("%Y-%m-%d"), _dobbs_performer_key(act))
        if key in seen:
            continue
        seen.add(key)
        rows.append(_dobbs_row(
            start.strftime("%Y-%m-%d"), act, fmt_time(ev),
            ev.get("url") or DOBBS_VENUE_PAGE, DOBBS_VENUE_PAGE, price_from(ev),
        ))
    return rows


def _jsonld_event_items(html):
    items = []
    for block in re.findall(
        r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>([\s\S]*?)</script>',
        html or "", re.I,
    ):
        try:
            data = json.loads(block)
        except Exception:
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            item = stack.pop(0)
            if isinstance(item, list):
                stack[0:0] = item
                continue
            if not isinstance(item, dict):
                continue
            if "@graph" in item and isinstance(item.get("@graph"), list):
                stack[0:0] = item["@graph"]
            items.append(item)
    return items


def parse_dobbs_jsonld(html, today=None, source=None, venue_scoped=None):
    today = today or today_ct()
    source = source or DOBBS_LIVE_PAGE
    if venue_scoped is None:
        venue_scoped = source == DOBBS_VENUE_PAGE
    rows = []
    seen = set()
    for item in _jsonld_event_items(html):
        types = item.get("@type")
        type_l = " ".join(types) if isinstance(types, list) else str(types or "")
        if "Event" not in type_l:
            continue
        title = unescape(item.get("name") or "")
        location = item.get("location") or {}
        loc_name = ""
        if isinstance(location, dict):
            loc_name = unescape(location.get("name") or "")
        elif location:
            loc_name = unescape(location)
        if not is_dobbs_venue_name(loc_name):
            continue
        if not title or not _dobbs_is_music(title, [], loc_name, venue_scoped=venue_scoped):
            continue
        start_s = item.get("startDate") or ""
        try:
            start = to_ct(dt.datetime.fromisoformat(start_s.replace("Z", "+00:00")))
        except Exception:
            continue
        if start.date() < today:
            continue
        act = dobbs_performer(title)
        if not act:
            continue
        time = "All day" if "T" not in start_s else start.strftime("%-I:%M%p").lower().replace(":00", "")
        key = (start.strftime("%Y-%m-%d"), _dobbs_performer_key(act))
        if key in seen:
            continue
        seen.add(key)
        rows.append(_dobbs_row(
            start.strftime("%Y-%m-%d"), act, time,
            item.get("url") or source, source, "",
        ))
    return rows


def _response_url(response, fallback=""):
    return str(getattr(response, "url", "") or fallback or "")


def _query_kept(response, request_url, required):
    final = _response_url(response, request_url)
    return all(token in final for token in required)


def _tribe_payload_is_venue_filtered(payload):
    events = payload.get("events") if isinstance(payload, dict) else payload
    if not isinstance(events, list):
        return False
    if not events:
        return True
    matched = 0
    for item in events:
        if not isinstance(item, dict):
            continue
        venue = item.get("venue") or {}
        venue_id = str(venue.get("id") or "") if isinstance(venue, dict) else ""
        name = ""
        if isinstance(venue, dict):
            name = unescape(venue.get("venue") or "")
        elif venue:
            name = unescape(venue)
        if venue_id == DOBBS_TRIBE_VENUE_ID or is_dobbs_venue_name(name):
            matched += 1
    return matched > 0


def _dobbs_fetch(url, getter=None, accept=None):
    if getter:
        return getter(url, accept=accept)
    return fetch_polite(url, ua=UA_HCB, accept=accept)


def _merge_dobbs_rows(groups):
    merged = []
    for rows in groups:
        merged.extend(rows or [])
    return dedupe_dobbs_rows(merged)


def scrape_dobbs(today=None, getter=None, existing=None, stored=None):
    """Pull Salvador DOBBS music nights from every Boerne Life venue source."""
    today = today or today_ct()
    end = today + dt.timedelta(days=HORIZON_DAYS)
    errors = []
    venue_groups = []
    extra_groups = []
    venue_ok = False
    tribe_ok = False
    venue_jsonld_ok = False

    rest_url = "%s?venue=%s&per_page=50&start_date=%s&end_date=%s" % (
        DOBBS_REST, DOBBS_TRIBE_VENUE_ID, today.isoformat(), end.isoformat(),
    )
    try:
        url = rest_url
        pages = 0
        tribe_rows = []
        while url and pages < 4:
            response = _dobbs_fetch(url, getter=getter, accept="application/json,*/*")
            if not _query_kept(response, url, ("venue=%s" % DOBBS_TRIBE_VENUE_ID,)):
                raise RuntimeError("Tribe redirect dropped venue query")
            payload = response.json() if hasattr(response, "json") else json.loads(
                response.text if hasattr(response, "text") else response
            )
            if not _tribe_payload_is_venue_filtered(payload):
                raise RuntimeError("Tribe payload is not filtered to Salvador DOBBS")
            tribe_rows.extend(parse_dobbs_tribe(payload, today=today))
            url = payload.get("next_rest_url") if isinstance(payload, dict) else None
            if url and ("venue=%s" % DOBBS_TRIBE_VENUE_ID) not in url:
                raise RuntimeError("Tribe next page dropped venue query")
            pages += 1
        if url:
            log("warning: %s Tribe pagination stopped after %d pages" % (DOBBS_VENUE, pages))
            venue_groups.append(tribe_rows)
            venue_ok = bool(tribe_rows)
            raise RuntimeError("Tribe pagination stopped before the full venue feed")
        if not tribe_rows:
            raise RuntimeError("Tribe venue feed returned no Salvador DOBBS events")
        venue_groups.append(tribe_rows)
        venue_ok = True
        tribe_ok = True
        rows = dedupe_dobbs_rows(tribe_rows, existing=existing)
        _guard_scrape_result(DOBBS_VENUE, rows, stored=stored, today=today)
        return rows
    except Exception as e:
        errors.append("tribe: %s" % e)
        log("warning: %s Tribe REST failed (%s)" % (DOBBS_VENUE, e))

    try:
        response = _dobbs_fetch(DOBBS_ICAL, getter=getter, accept="text/calendar,text/html,*/*")
        if not _query_kept(response, DOBBS_ICAL, ("ical=1",)):
            raise RuntimeError("iCal redirect dropped calendar query")
        text = response.text if hasattr(response, "text") else str(response)
        if "BEGIN:VCALENDAR" not in text:
            raise RuntimeError("iCal endpoint returned HTML")
        venue_groups.append(parse_dobbs_ical(text, today=today, venue_scoped=True))
        venue_ok = True
    except Exception as e:
        errors.append("venue ical: %s" % e)
        log("warning: %s venue iCal failed (%s)" % (DOBBS_VENUE, e))

    try:
        response = _dobbs_fetch(DOBBS_VENUE_PAGE, getter=getter, accept="text/html,*/*")
        html = response.text if hasattr(response, "text") else str(response)
        if not (html or "").strip():
            raise RuntimeError("venue page returned empty HTML")
        if "application/ld+json" not in html.lower() and "salvador" not in html.lower():
            raise RuntimeError("venue page markup changed")
        venue_rows = parse_dobbs_jsonld(
            html, today=today, source=DOBBS_VENUE_PAGE, venue_scoped=True,
        )
        if not venue_rows:
            raise RuntimeError("venue page JSON-LD missing Salvador DOBBS events")
        venue_groups.append(venue_rows)
        venue_ok = True
        venue_jsonld_ok = True
    except Exception as e:
        errors.append("venue jsonld: %s" % e)
        log("warning: %s venue JSON-LD failed (%s)" % (DOBBS_VENUE, e))

    try:
        response = _dobbs_fetch(DOBBS_MUSIC_ICAL, getter=getter, accept="text/calendar,text/html,*/*")
        if not _query_kept(response, DOBBS_MUSIC_ICAL, ("ical=1",)):
            raise RuntimeError("music iCal redirect dropped calendar query")
        text = response.text if hasattr(response, "text") else str(response)
        if "BEGIN:VCALENDAR" not in text:
            raise RuntimeError("iCal endpoint returned HTML")
        extra_groups.append(parse_dobbs_ical(text, today=today))
    except Exception as e:
        errors.append("music ical: %s" % e)
        log("warning: %s music iCal failed (%s)" % (DOBBS_VENUE, e))

    try:
        response = _dobbs_fetch(DOBBS_LIVE_PAGE, getter=getter, accept="text/html,*/*")
        html = response.text if hasattr(response, "text") else str(response)
        if not (html or "").strip():
            raise RuntimeError("live-music page returned empty HTML")
        extra_groups.append(parse_dobbs_jsonld(html, today=today, source=DOBBS_LIVE_PAGE))
    except Exception as e:
        errors.append("live jsonld: %s" % e)
        log("warning: %s live-music JSON-LD failed (%s)" % (DOBBS_VENUE, e))

    if not venue_ok:
        raise RuntimeError(
            "%s venue sources failed: %s" % (DOBBS_VENUE, "; ".join(errors)[:280])
        )
    rows = _merge_dobbs_rows(venue_groups + extra_groups)
    structured = any(group for group in venue_groups)
    only_general = (not structured) and bool(rows)
    _guard_scrape_result(
        DOBBS_VENUE, rows, stored=stored, today=today, only_general=only_general,
    )
    return dedupe_dobbs_rows(rows, existing=existing)


def in_window(row, lo, hi):
    return lo <= row.get("date", "") <= hi


def dedupe(events):
    """Drop exact repeats, then merge same-venue/same-time artist-name variants."""
    seen, exact = set(), []
    for e in sorted(events, key=lambda e: (e["date"], e.get("time", ""), e["venue"], e["act"])):
        k = (e["date"], e["venue"], e["act"].lower())
        if k in seen:
            continue
        seen.add(k)
        exact.append(e)
    merged = []
    for event in exact:
        match_idx = None
        for idx, existing in enumerate(merged):
            if catalog.events_are_duplicates(existing, event):
                match_idx = idx
                break
        if match_idx is None:
            merged.append(event)
            continue
        current = merged[match_idx]
        if catalog.event_richness(event) > catalog.event_richness(current):
            merged[match_idx] = catalog.merge_duplicate_events(event, current)
        else:
            merged[match_idx] = catalog.merge_duplicate_events(current, event)
    return merged


def load_previous():
    pf = BASE / "events.json"
    if not pf.exists():
        pf = BASE / "data" / "events.json"
    prev_events, prev_health = {}, {}
    if not pf.exists():
        return prev_events, prev_health
    try:
        data = json.loads(pf.read_text(encoding="utf-8"))
    except Exception:
        return prev_events, prev_health
    for e in data.get("events", []):
        prev_events.setdefault(e.get("venue", ""), []).append(e)
    prev_health = data.get("venue_health") or {}
    return prev_events, prev_health


def apply_groups(events):
    for e in events:
        e["group"] = AREA_GROUP.get(e.get("area", ""), e.get("area", ""))
        # Seed files from Phase 1 used a combined Helotes / North SA label.
        if e["group"] == "Hill Country / N. San Antonio":
            e["group"] = "Helotes" if e.get("area") == "Helotes" else "North SA"
    return events


def health_entry(status, count, last_ok, error=None):
    return {"status": status, "count": count, "last_ok": last_ok, "error": error}


def run_job(name_or_names, fn, prev_events, prev_health, lo, hi, now_iso):
    venues = name_or_names if isinstance(name_or_names, (list, tuple)) else [name_or_names]
    health = {}
    collected = []
    try:
        rows = fn() or []
        rows = [r for r in rows if in_window(r, lo, hi)]
        by_venue = {v: [] for v in venues}
        for r in rows:
            by_venue.setdefault(r["venue"], []).append(r)
        for v in venues:
            vrows = by_venue.get(v, [])
            collected.extend(vrows)
            health[v] = health_entry("ok", len(vrows), now_iso, None)
            log("%s: %d events (live)" % (v, len(vrows)))
        # Comfort parser may emit only kept venues; still mark requested ones.
        return collected, health
    except Exception as e:
        log("!! %s failed (%s)" % (", ".join(venues), e))
        traceback.print_exc()
        for v in venues:
            fb = [r for r in prev_events.get(v, []) if in_window(r, lo, hi)]
            last_ok = (prev_health.get(v) or {}).get("last_ok")
            status = "fallback" if fb else "error"
            health[v] = health_entry(status, len(fb), last_ok, str(e)[:300])
            collected.extend(fb)
            log("   keeping %d cached rows for %s" % (len(fb), v))
        return collected, health


def collect(prev_events=None, prev_health=None):
    today = today_ct()
    lo = today.isoformat()
    hi = (today + dt.timedelta(days=HORIZON_DAYS)).isoformat()
    now_iso = now_ct().isoformat(timespec="seconds")
    if prev_events is None or prev_health is None:
        loaded_events, loaded_health = load_previous()
        prev_events = prev_events if prev_events is not None else loaded_events
        prev_health = prev_health if prev_health is not None else loaded_health

    events = []
    venue_health = {}

    jobs = [(["Gruene Hall"], scrape_gruene_hall)]
    for cfg in ICAL_VENUES:
        if cfg["venue"] == "Gruene Hall":
            continue
        if cfg["venue"] == "The Bevy Hotel":
            jobs.append((["The Bevy Hotel"], scrape_bevy))
            continue
        if cfg["venue"] == "The Dodging Duck Brewhaus":
            jobs.append((["The Dodging Duck Brewhaus"], scrape_duck))
            continue
        if cfg["venue"] == "The Pearl":
            jobs.append((["The Pearl"], scrape_pearl))
            continue
        jobs.append(([cfg["venue"]], lambda c=cfg: scrape_ical_venue(c)))
    jobs.extend([
        (["Cocky Rooster Bar", "8th Street Market"], scrape_comfort),
        ([BENDING_BRANCH_VENUE], scrape_bending_branch),
        (["John T. Floore's Country Store"], scrape_floores),
        ([JOSABIS_VENUE], scrape_josabis),
        (["Sam's Burger Joint"], scrape_sams),
        (["Free Roam Brewing Company"], scrape_freeroam),
        (["Shopping with Siobhain"], scrape_siobhain),
        (["Whitewater Amphitheater"], scrape_whitewater),
        (["Tapatio Springs Resort"], scrape_tapatio),
        (["Cave Without a Name"], scrape_cave),
        (["Boerne Market Days"], scrape_market_days),
        ([CIBOLO_VENUE], scrape_cibolo_farmers_market),
        ([BOERNE_FM_VENUE], scrape_boerne_farmers_market),
        ([GRUENE_MD_VENUE], scrape_gruene_market_days),
        ([NB_FM_VENUE], scrape_nb_farmers_market),
        ([FBG_TD_VENUE], scrape_fbg_trade_days),
        ([HELOTES_MP_VENUE], scrape_helotes_marketplace),
        ([BANDERA_MD_VENUE], scrape_bandera_market_days),
        (["11th Street Cowboy Bar"], scrape_11th_street),
        ([LONGHORN_VENUE], scrape_longhorn),
        ([WILDHORSE_VENUE], scrape_wildhorse),
        (["Flying L Ranch Resort — Wild West Bar & Grill"], scrape_flying_l),
        ([LUCKENBACH_VENUE], scrape_luckenbach),
        ([HONDOS_VENUE], scrape_hondos),
        ([CROSSROADS_VENUE], scrape_crossroads),
        ([ROCKBOX_VENUE], scrape_rockbox),
        ([ALTSTADT_VENUE], scrape_altstadt),
        ([HILLTOP_VENUE], scrape_hilltop),
        ([ALBERT_VENUE], scrape_albert),
        ([BARONS_VENUE], lambda stored=prev_events.get(BARONS_VENUE, []): scrape_barons_creekside(stored=stored)),
        ([DOBBS_VENUE], lambda stored=prev_events.get(DOBBS_VENUE, []): scrape_dobbs(stored=stored)),
    ])

    for venues, fn in jobs:
        rows, health = run_job(venues, fn, prev_events, prev_health, lo, hi, now_iso)
        events.extend(rows)
        venue_health.update(health)

    pdf_rows, pdf_health = collect_visit_bandera_pdf(
        prev_events, prev_health, lo, hi, now_iso, events
    )
    events.extend(pdf_rows)
    venue_health.update(pdf_health)

    events = apply_groups(events)
    events = [e for e in events if in_window(e, lo, hi)]
    events = dedupe(events)
    events = dedupe_dobbs_events(events)
    events = apply_event_overrides(events)

    # Recount after window/dedupe so health counts match published rows.
    counts = {}
    for e in events:
        counts[e["venue"]] = counts.get(e["venue"], 0) + 1
    for v, h in venue_health.items():
        if h["status"] in ("ok", "fallback"):
            h["count"] = counts.get(v, 0)

    out = {
        "generated": now_iso,
        "timezone": "America/Chicago",
        "window": {"start": lo, "end": hi, "days": HORIZON_DAYS},
        "count": len(events),
        "venue_health": venue_health,
        "events": events,
    }
    return out


def main():
    out = collect()
    (BASE / "events.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (BASE / "data").mkdir(exist_ok=True)
    (BASE / "data" / "events.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    log("WROTE events.json: %d events (%s .. %s)" % (out["count"], out["window"]["start"], out["window"]["end"]))
    failed = [v for v, h in out["venue_health"].items() if h["status"] != "ok"]
    if failed:
        log("venues not live-ok: %s" % ", ".join(failed))
    return out


if __name__ == "__main__":
    main()
