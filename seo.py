"""SEO copy, town landing pages, sitemap helpers, and JSON-LD builders."""
from __future__ import annotations

import datetime as dt
import re
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import artists
import catalog

CT = ZoneInfo("America/Chicago")

HOME_TITLE = "Texas Hill Country Live Music & Events Calendar | Hill Country Beat"
HOME_DESCRIPTION = (
    "Upcoming live music and events in Boerne, Comfort, Luckenbach, Fredericksburg, "
    "Gruene, New Braunfels, Helotes, Bandera, and North San Antonio, updated daily."
)
VENUES_TITLE = "Texas Hill Country Music Venues & Stages | Hill Country Beat"
VENUES_DESCRIPTION = (
    "Browse Texas Hill Country music venues by town in Boerne, Comfort, Luckenbach, "
    "Fredericksburg, Gruene, Helotes, Bandera, and North San Antonio, with addresses."
)
SUBMIT_TITLE = "Submit a Hill Country Event | Hill Country Beat"
SUBMIT_DESCRIPTION = (
    "Submit a Hill Country event for editorial review: live music, markets, theater, "
    "and community listings from Boerne, Comfort, Luckenbach, Fredericksburg, and Bandera."
)
ARTISTS_TITLE = "Texas Hill Country Artists & Headliners | Hill Country Beat"
ARTISTS_DESCRIPTION = (
    "Local Hill Country artists and touring headliners on the calendar, with live "
    "upcoming show counts, next dates, and official artist links."
)

HOME_INTRO = (
    "Hill Country Beat is the daily calendar for live music, concerts, festivals, "
    "markets, and theater across Boerne, Comfort, Luckenbach, Fredericksburg, Gruene, "
    "New Braunfels, Helotes, Bandera, and North San Antonio. Flagship stages include "
    "Gruene Hall, John T. Floore's Country Store, Krause's Cafe, Singing Water "
    "Vineyards, Free Roam Brewing, and Sam's Burger Joint. Open a town page for local "
    "listings, weekend shows, and free events worth the drive."
)

LANDING_TOWNS = [
    {
        "slug": "boerne",
        "label": "Boerne",
        "group": "Boerne",
        "title": "Boerne Live Music & Events Calendar | Hill Country Beat",
        "description": (
            "Boerne live music, markets, and events: Free Roam Brewing, Tapatio Springs, "
            "Cave Without a Name, and Boerne Market Days on one local calendar."
        ),
        "h1": "Boerne live music and events",
        "intro": (
            "Boerne keeps a walkable Main Street calendar of brewery sets, resort concerts, "
            "and monthly market days. Free Roam Brewing, The Dodging Duck Brewhaus, Tapatio "
            "Springs Resort, Cave Without a Name, The Bevy Hotel, and Boerne Market Days "
            "anchor the town listings. Check tonight, this weekend, or free shows before "
            "you head into the hills."
        ),
    },
    {
        "slug": "comfort",
        "label": "Comfort",
        "group": "Comfort",
        "title": "Comfort TX Live Music, Wine & Events | Hill Country Beat",
        "description": (
            "Comfort, Texas live music, wine, and events at Singing Water Vineyards, "
            "Bending Branch Winery, 8th Street Market, and Front Street venues nearby."
        ),
        "h1": "Comfort live music, wine, and events",
        "intro": (
            "Comfort is a small Hill Country town built around Front Street, tasting rooms, "
            "and weekend music. Singing Water Vineyards, Bending Branch Winery, Cocky Rooster "
            "Bar, 8th Street Market, and Shopping with Siobhain fill the local calendar. Use "
            "this page for Comfort shows, markets, and free afternoon sets."
        ),
    },
    {
        "slug": "luckenbach",
        "label": "Luckenbach",
        "group": "Luckenbach",
        "title": "Luckenbach TX Live Music & Events Calendar | Hill Country Beat",
        "description": (
            "Luckenbach live music and events: dance-hall shows, biergarten sets, "
            "pickers' circles, and weekend listings from Luckenbach Texas, updated daily."
        ),
        "h1": "Luckenbach live music and events",
        "intro": (
            "Luckenbach is the dance-hall town southeast of Fredericksburg, built around "
            "a general store, biergarten, and daily pickers' circles. Luckenbach Texas "
            "posts dance-hall nights, weekend festivals, and free afternoon sets on one "
            "calendar. Check tonight, this weekend, or ticketed concerts before you head "
            "out the Town Loop."
        ),
        "nearby": {"slug": "fredericksburg", "label": "Fredericksburg"},
    },
    {
        "slug": "fredericksburg",
        "label": "Fredericksburg",
        "group": "Fredericksburg",
        "title": "Fredericksburg TX Live Music & Events | Hill Country Beat",
        "description": (
            "Fredericksburg live music and events at Hondo's on Main, Crossroads Saloon, "
            "Rockbox Theater, Altstadt Brewery, Hill Top Cafe, and Albert Dance Hall."
        ),
        "h1": "Fredericksburg live music and events",
        "intro": (
            "Fredericksburg keeps a Main Street calendar of songwriter stages, dance halls, "
            "and brewery sets. Hondo's on Main, Crossroads Saloon, Rockbox Theater, "
            "Altstadt Brewery, Hill Top Cafe, and Albert Dance Hall near town fill the "
            "local listings. Check tonight, this weekend, or free shows before you drive "
            "into Gillespie County."
        ),
        "nearby": {"slug": "luckenbach", "label": "Luckenbach"},
    },
    {
        "slug": "gruene",
        "label": "Gruene",
        "group": "Gruene / New Braunfels",
        "title": "Gruene TX Live Music & Events | Hill Country Beat",
        "description": (
            "Live music and events in Gruene and nearby New Braunfels, with dance-hall nights, "
            "weekend listings and venues updated daily."
        ),
        "h1": "Gruene live music and events",
        "intro": (
            "Gruene is the historic dance-hall district on the Guadalupe, with Gruene Hall as "
            "the flagship stage for Texas country, Americana, and touring acts. This page lists "
            "Gruene and New Braunfels shows together, including Krause's Cafe, Brauntex Theatre, "
            "and Whitewater Amphitheater. Filter by weekend, free admission, or live music."
        ),
    },
    {
        "slug": "new-braunfels",
        "label": "New Braunfels",
        "group": "Gruene / New Braunfels",
        "title": "New Braunfels Concerts, Gruene & Events | Hill Country Beat",
        "description": (
            "New Braunfels concerts and events, including Krause's Cafe, Brauntex Theatre, "
            "Whitewater Amphitheater, and Gruene Hall listings on one calendar."
        ),
        "h1": "New Braunfels concerts and events",
        "intro": (
            "New Braunfels pairs river-town nights with a deep live-music bench, from Krause's "
            "Cafe and Brauntex Theatre downtown to Whitewater Amphitheater and Gruene Hall. "
            "This calendar gathers those stages in one New Braunfels view, with the same Gruene "
            "listings under a distinct local heading. Search artists or jump to this weekend."
        ),
    },
    {
        "slug": "helotes",
        "label": "Helotes",
        "group": "Helotes",
        "title": "Helotes Live Music, Floore's & Josabi's | Hill Country Beat",
        "description": (
            "Helotes live music at John T. Floore's Country Store and Josabi's, with upcoming "
            "concerts, dance-hall nights, and weekend listings."
        ),
        "h1": "Helotes live music and events",
        "intro": (
            "Helotes is the west-side Hill Country stop best known for John T. Floore's Country "
            "Store, a historic dance hall on Old Bandera Road, and Josabi's, an outdoor concert "
            "venue on TX-16. This page tracks upcoming Helotes concerts and other local listings "
            "in one place. Check tonight, this weekend, or search the calendar before you drive "
            "out from San Antonio."
        ),
    },
    {
        "slug": "bandera",
        "label": "Bandera",
        "group": "Bandera",
        "title": "Bandera TX Live Music & Events Calendar | Hill Country Beat",
        "description": (
            "Live country music, honky-tonks, and weekend events in Bandera, TX — including "
            "11th Street Cowboy Bar and Flying L Ranch."
        ),
        "h1": "Bandera live music and events",
        "intro": (
            "Bandera is the Cowboy Capital of the World, a Hill Country town built around "
            "honky-tonks, dance halls, and weekend country music. 11th Street Cowboy Bar, "
            "Arkey Blue's Silver Dollar, Flying L Ranch Resort's Wild West Bar & Grill, and "
            "the Main Street honky-tonks anchor the local listings. Check tonight, this "
            "weekend, or free shows before you head west."
        ),
    },
    {
        "slug": "north-sa",
        "label": "North SA",
        "group": "North SA",
        "title": "North San Antonio Live Music & Events | Hill Country Beat",
        "description": (
            "North San Antonio live music and events at The Pearl and Sam's Burger Joint, "
            "with concerts, markets, and weekend listings on the daily calendar."
        ),
        "h1": "North San Antonio live music and events",
        "intro": (
            "North San Antonio coverage focuses on The Pearl and Sam's Burger Joint, two venues "
            "that pull Hill Country crowds in for markets, touring acts, and weeknight music. "
            "This page keeps those listings separate from Boerne and Helotes while staying on "
            "the same daily calendar. Filter free shows, live music, or this weekend."
        ),
    },
]

LANDING_SLUGS = tuple(town["slug"] for town in LANDING_TOWNS)
TOWN_PAGES = {town["slug"]: town for town in LANDING_TOWNS}

MARKET_VENUES = {
    "Boerne Market Days",
    "8th Street Market",
    "The Pearl",
    "Cibolo Farmers Market at Herff Farm",
    "Boerne Farmers Market",
    "Gruene Market Days",
    "New Braunfels Farmers Market",
    "Fredericksburg Trade Days",
    "Helotes MarketPlace",
    "Bandera Market Days",
}
THEATER_VENUES = {"Brauntex Theatre"}
ADDRESS_RE = re.compile(
    r"^(?P<street>.+),\s*(?P<city>[^,]+),\s*(?P<region>[A-Z]{2})\s+(?P<postal>\d{5})(?:-\d{4})?$"
)
PRICE_DOLLAR_RE = re.compile(r"\$\s*(\d+(?:\.\d+)?)")
PRICE_BARE_RE = re.compile(r"^(\d+(?:\.\d+)?)$")

AI_CRAWLERS = (
    "OAI-SearchBot",
    "ChatGPT-User",
    "PerplexityBot",
    "Claude-SearchBot",
    "Googlebot",
    "Bingbot",
)


def town_page(slug: str) -> dict | None:
    return TOWN_PAGES.get((slug or "").strip().lower())


def landing_slug_for(event: dict) -> str:
    area = (event.get("area") or "").strip()
    town = catalog.town_for(event)
    if area == "Luckenbach" or town == "Luckenbach":
        return "luckenbach"
    if area == "Fredericksburg" or town == "Fredericksburg" or area.startswith("Albert"):
        return "fredericksburg"
    if area == "Gruene" or area.startswith("Gruene"):
        return "gruene"
    if area == "New Braunfels" or "New Braunfels" in area:
        return "new-braunfels"
    mapping = {
        "Boerne": "boerne",
        "Comfort": "comfort",
        "Helotes": "helotes",
        "Bandera": "bandera",
        "Luckenbach": "luckenbach",
        "Fredericksburg": "fredericksburg",
        "North SA": "north-sa",
        "Gruene / New Braunfels": "gruene",
    }
    return mapping.get(town, catalog.town_slug(town) or "boerne")


def town_chip_active(town_param: str, chip: dict, page_slug: str = "") -> bool:
    if page_slug:
        return page_slug == chip["slug"]
    raw = (town_param or "").strip()
    if not raw:
        return False
    lowered = raw.lower()
    if lowered == chip["slug"]:
        return True
    mapped = catalog.TOWN_SLUGS.get(lowered, raw if raw in {t[0] for t in catalog.TOWNS} else "")
    if mapped != chip["group"]:
        return False
    if chip["group"] != "Gruene / New Braunfels":
        return True
    return lowered in {"gruene-new-braunfels", "gruene / new braunfels"}


def parse_postal_address(address: str, fallback_locality: str = "") -> dict:
    text = (address or "").strip()
    match = ADDRESS_RE.match(text)
    payload = {
        "@type": "PostalAddress",
        "addressRegion": "TX",
        "addressCountry": "US",
    }
    if match:
        payload["streetAddress"] = match.group("street").strip()
        payload["addressLocality"] = match.group("city").strip()
        payload["addressRegion"] = match.group("region").strip()
        payload["postalCode"] = match.group("postal").strip()
        return payload
    if text:
        payload["streetAddress"] = text
    if fallback_locality:
        payload["addressLocality"] = fallback_locality
    return payload


def parse_offer_price(price: str):
    """Return the lowest honest ticket price as a string, or None when unknown."""
    raw = (price or "").strip()
    if not raw:
        return None
    if raw.lower().startswith("free"):
        return "0"
    cleaned = raw.replace(",", "")
    amounts = [float(match.group(1)) for match in PRICE_DOLLAR_RE.finditer(cleaned)]
    if not amounts:
        bare = PRICE_BARE_RE.fullmatch(cleaned)
        if bare:
            amounts = [float(bare.group(1))]
    if not amounts:
        return None
    lowest = min(amounts)
    if lowest.is_integer():
        return str(int(lowest))
    text = f"{lowest:.2f}".rstrip("0").rstrip(".")
    return text


def chicago_clock_iso(event: dict, parsed_time) -> str:
    date_s = event.get("date") or ""
    try:
        day = dt.date.fromisoformat(date_s)
    except ValueError:
        return date_s
    if not parsed_time:
        return date_s
    hour, minute = parsed_time
    local = dt.datetime(day.year, day.month, day.day, hour, minute, tzinfo=CT)
    return local.isoformat(timespec="seconds")


def chicago_start_iso(event: dict) -> str:
    return chicago_clock_iso(event, catalog.parse_event_time(event.get("time") or ""))


def chicago_end_iso(event: dict, start_iso: str) -> str | None:
    """Use a stored end clock when the source provides one. Do not invent an end."""
    end_raw = (event.get("end_time") or event.get("endTime") or "").strip()
    parsed_end = catalog.parse_event_time(end_raw) if end_raw else None
    if parsed_end is None:
        parsed_end = catalog.parse_event_end_time(event.get("time") or "")
    if parsed_end is None:
        return None
    date_s = event.get("date") or ""
    try:
        day = dt.date.fromisoformat(date_s)
    except ValueError:
        return None
    hour, minute = parsed_end
    start_parsed = catalog.parse_event_time(event.get("time") or "")
    if start_parsed and (hour, minute) < start_parsed:
        day = day + dt.timedelta(days=1)
    local = dt.datetime(day.year, day.month, day.day, hour, minute, tzinfo=CT)
    return local.isoformat(timespec="seconds")


def chicago_stamp_iso(stamp: str) -> str | None:
    raw = (stamp or "").strip()
    if not raw:
        return None
    try:
        parsed = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=CT)
    return parsed.astimezone(CT).isoformat(timespec="seconds")


def origin_from_page_url(page_url: str) -> str:
    parts = urlsplit(page_url or "")
    if parts.scheme and parts.netloc:
        return f"{parts.scheme}://{parts.netloc}"
    return ""


def venue_schema_type(venue: str, category: str = "") -> str:
    if category == "Music":
        return "MusicVenue"
    if venue in MARKET_VENUES or category == "Festival/Market":
        return "Place"
    if venue in THEATER_VENUES or category == "Theater/Arts":
        return "Place"
    if category and category != "Music":
        return "Place"
    return "MusicVenue"


def event_jsonld(event: dict, *, page_url: str, description: str, image_url: str, place: dict) -> dict:
    music = catalog.is_music(event)
    venue_name = event.get("venue") or ""
    address = (place or {}).get("address") or ""
    locality = catalog.city_for(event)
    location = {
        "@type": "MusicVenue" if music or venue_schema_type(venue_name) == "MusicVenue" else "Place",
        "name": venue_name,
        "address": parse_postal_address(address, fallback_locality=locality),
    }
    if not music:
        location["@type"] = "Place"
    try:
        import venues
        published = venues.canonical_venue_name(venue_name)
        if published:
            origin = origin_from_page_url(page_url) or "https://hillcountrybeat.com"
            location["@id"] = venues.canonical_url(origin, published) + "#venue"
            location["@type"] = venues.schema_type(published)
            location["url"] = venues.canonical_url(origin, published)
    except Exception:
        pass
    start_iso = chicago_start_iso(event)
    payload = {
        "@context": "https://schema.org",
        "@type": "MusicEvent" if music else "Event",
        "name": event.get("act") or catalog.display_title(event),
        "startDate": start_iso,
        "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
        "eventStatus": "https://schema.org/EventScheduled",
        "location": location,
        "image": [image_url],
        "description": description,
        "url": page_url,
        "organizer": {
            "@type": "Organization",
            "name": venue_name,
            "url": catalog.safe_http_url(event.get("source") or "") or page_url,
        },
    }
    end_iso = chicago_end_iso(event, start_iso)
    if end_iso:
        payload["endDate"] = end_iso
    matched = artists.performer_jsonld(
        artists.match_event(event),
        base_url=origin_from_page_url(page_url),
    )
    if matched is not None:
        payload["performer"] = matched
    ticket_url = catalog.safe_http_url(event.get("ticket") or "")
    ended = catalog.event_is_ended(event)
    offer = {
        "@type": "Offer",
        "availability": (
            "https://schema.org/Discontinued" if ended else "https://schema.org/InStock"
        ),
        "url": ticket_url or page_url,
    }
    price = parse_offer_price(event.get("price") or "")
    if price is None and catalog.is_free(event):
        price = "0"
    if price is not None:
        offer["price"] = price
        offer["priceCurrency"] = "USD"
    valid_from = chicago_stamp_iso(event.get("created_at") or event.get("first_seen") or "")
    if valid_from:
        offer["validFrom"] = valid_from
    payload["offers"] = offer
    return payload


def website_jsonld(base_url: str) -> dict:
    base = base_url.rstrip("/")
    return {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": "Hill Country Beat",
        "url": base + "/",
        "potentialAction": {
            "@type": "SearchAction",
            "target": base + "/?q={search_term_string}",
            "query-input": "required name=search_term_string",
        },
    }


def item_list_jsonld(events, base_url: str, *, name: str) -> dict:
    base = base_url.rstrip("/")
    elements = []
    for index, event in enumerate(events, start=1):
        slug = event.get("slug") or ""
        elements.append({
            "@type": "ListItem",
            "position": index,
            "url": f"{base}/event/{slug}",
            "name": catalog.display_title(event),
        })
    return {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": name,
        "numberOfItems": len(elements),
        "itemListElement": elements,
    }


def artists_jsonld(artist_rows, base_url: str) -> dict:
    base = base_url.rstrip("/")
    elements = []
    for index, artist in enumerate(artist_rows, start=1):
        item = {
            "@type": artist.get("schema_type") or "MusicGroup",
            "name": artist.get("name") or "",
            "url": f"{base}/artists/{artist.get('slug') or ''}",
        }
        if artist.get("website"):
            item["sameAs"] = [artist["website"], *(artist.get("same_as") or [])]
        elif artist.get("same_as"):
            item["sameAs"] = list(artist["same_as"])
        elements.append({
            "@type": "ListItem",
            "position": index,
            "url": item["url"],
            "name": item["name"],
            "item": item,
        })
    return {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Hill Country artists and headliners",
        "numberOfItems": len(elements),
        "itemListElement": elements,
    }


def venues_jsonld(venues, base_url: str) -> dict:
    graph = []
    published = None
    try:
        import venues as venue_pages
        published = venue_pages
    except Exception:
        published = None
    for venue in venues:
        name = venue.get("venue") or ""
        schema_type = venue_schema_type(name)
        item = {
            "@type": schema_type if schema_type == "MusicVenue" else "LocalBusiness",
            "name": name,
            "url": venue.get("website") or (base_url.rstrip("/") + "/venues"),
            "address": parse_postal_address(venue.get("address") or "", fallback_locality=venue.get("town") or ""),
        }
        if schema_type == "MusicVenue":
            item["@type"] = ["MusicVenue", "LocalBusiness"]
        if published and published.is_published(name):
            item["@id"] = published.canonical_url(base_url, name) + "#venue"
            item["url"] = published.canonical_url(base_url, name)
            item["@type"] = published.schema_type(name)
            website = venue.get("website") or ""
            if website:
                item["sameAs"] = [website]
        graph.append(item)
    return {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Texas Hill Country music venues",
        "numberOfItems": len(graph),
        "itemListElement": [
            {"@type": "ListItem", "position": index, "item": item}
            for index, item in enumerate(graph, start=1)
        ],
    }


def sitemap_lastmod(last_refresh: str | None, events=None, today: dt.date | None = None) -> str:
    today = today or catalog.today_ct()
    raw = (last_refresh or "").strip()
    if raw:
        try:
            stamp = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=CT)
            return stamp.astimezone(CT).date().isoformat()
        except ValueError:
            if re.match(r"^\d{4}-\d{2}-\d{2}", raw):
                return raw[:10]
    dates = [event.get("date") for event in (events or []) if event.get("date")]
    if dates:
        return max(dates)
    return today.isoformat()


def robots_txt(base_url: str) -> str:
    base = base_url.rstrip("/")
    blocks = []
    for agent in AI_CRAWLERS:
        blocks.append(f"User-agent: {agent}\nAllow: /\nDisallow: /admin\n")
    blocks.append("User-agent: *\nAllow: /\nDisallow: /admin\n")
    blocks.append(f"Sitemap: {base}/sitemap.xml\n")
    return "\n".join(blocks)


def llms_txt(base_url: str) -> str:
    base = base_url.rstrip("/")
    town_lines = []
    for town in LANDING_TOWNS:
        href = f"{base}/{town['slug']}"
        if town["slug"] == "luckenbach":
            href = f"{base}/venues/luckenbach-texas"
        town_lines.append(f"- [{town['label']}]({href}): {town['h1']}")
    town_lines = "\n".join(town_lines)
    venue_lines = ""
    try:
        import venues
        venue_lines = "\n".join(
            f"- [{name}]({base}{venues.page_path(name)}): {name} schedule and upcoming shows"
            for name in venues.published_names()
        )
    except Exception:
        venue_lines = ""
    return f"""# Hill Country Beat

> Daily-updated live music, concerts, festivals, markets, and theater across Boerne, Comfort, Luckenbach, Fredericksburg, Gruene, New Braunfels, Helotes, Bandera, and North San Antonio.

Hill Country Beat is a local Texas Hill Country events calendar. Listings come from official venue calendars and editorial review.

## Primary sources

- [Upcoming events JSON]({base}/events.json): Machine-readable upcoming events feed
- [Venue directory]({base}/venues): Tracked Hill Country venues, markets, and stages
- [Artist directory]({base}/artists): Local artists and headliners with upcoming shows
- [Submit a Hill Country event]({base}/submit): Community desk for editorial review
- [Thursday Picks newsletter]({base}/subscribe): Weekly Hill Country picks signup
- [Homepage Thursday Picks signup]({base}/#thursday-picks): Newsletter form on the calendar

## Town calendars

{town_lines}

## Venue schedules

{venue_lines}

## Bandera honky-tonks

Bandera listings include 11th Street Cowboy Bar, Arkey Blue's Silver Dollar, The Longhorn at Way Back Texas, First National Ice Haus, Wildhorse Saloon, and Flying L Ranch.

## Luckenbach and Fredericksburg

Luckenbach listings come from Luckenbach Texas. Fredericksburg listings include Hondo's on Main, Crossroads Saloon, Rockbox Theater, Altstadt Brewery, Hill Top Cafe, and Albert Dance Hall.
"""
