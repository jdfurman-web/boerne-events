#!/usr/bin/env python3
"""Builds the public Boerne-area events site from events.json.

Writes index.html plus robots.txt, sitemap.xml, favicon, and a 1200x630 PNG
social preview. Event data is embedded so the page works on static hosting.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import pathlib
import re
from zoneinfo import ZoneInfo

BASE = pathlib.Path(__file__).parent
CT = ZoneInfo("America/Chicago")
SITE_URL = "https://jdfurman-web.github.io/boerne-events/"
SITE_TITLE = "Boerne Area Live Music & Events"
SITE_DESC = (
    "A daily-updated calendar of live music, festivals, markets, and theater "
    "across Boerne, Gruene, Comfort, and the northern San Antonio Hill Country."
)

# Fill these in once the brand accounts exist. Empty values stay hidden.
SOCIAL = {
    "x": "",
    "instagram": "",
    "facebook": "",
}


def chicago_today():
    return dt.datetime.now(CT).date()


def upcoming_events(events, today=None):
    today = today or chicago_today()
    iso = today.isoformat()
    return [e for e in events if e.get("date", "") >= iso]


def slugify(ev):
    raw = "%s-%s-%s" % (ev.get("date", ""), ev.get("venue", ""), ev.get("act", ""))
    slug = re.sub(r"[^a-z0-9]+", "-", raw.lower()).strip("-")
    return slug[:80] or "event"


def load_data():
    return json.loads((BASE / "events.json").read_text(encoding="utf-8"))


def write_favicon():
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (64, 64), (122, 58, 20, 255))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((2, 2, 61, 61), radius=14, fill=(176, 83, 31, 255))
    d.ellipse((14, 36, 30, 52), outline=(253, 243, 230, 255), width=3)
    d.ellipse((34, 32, 50, 48), outline=(253, 243, 230, 255), width=3)
    d.line((28, 40, 28, 16), fill=(253, 243, 230, 255), width=3)
    d.line((48, 36, 48, 14), fill=(253, 243, 230, 255), width=3)
    d.line((28, 16, 48, 14), fill=(253, 243, 230, 255), width=3)
    img.save(BASE / "favicon.png")
    img.resize((32, 32), Image.Resampling.LANCZOS).save(BASE / "favicon.ico")
    img.resize((180, 180), Image.Resampling.LANCZOS).save(BASE / "apple-touch-icon.png")


def write_og_image(event_count, venue_count):
    from PIL import Image, ImageDraw, ImageFont
    w, h = 1200, 630
    img = Image.new("RGB", (w, h), (83, 42, 16))
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / h
        r = int(168 - 70 * t)
        g = int(81 - 40 * t)
        b = int(31 - 15 * t)
        d.line((0, y, w, y), fill=(r, g, b))
    d.ellipse((860, 70, 1120, 330), fill=(240, 180, 99))
    d.polygon([(0, 430), (280, 390), (620, 450), (980, 400), (1200, 440), (1200, 630), (0, 630)], fill=(70, 33, 12))
    try:
        title_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", 64)
        sub_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 28)
        small_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 24)
    except Exception:
        title_font = sub_font = small_font = ImageFont.load_default()
    d.text((72, 150), "Boerne Live Music", font=title_font, fill=(253, 243, 230))
    d.text((72, 230), "& Events", font=title_font, fill=(246, 217, 189))
    d.text((72, 340), "Hill Country happenings, refreshed every morning", font=sub_font, fill=(244, 220, 196))
    d.text((72, 500), "%d upcoming events  ·  %d venues  ·  next 50 days" % (event_count, venue_count),
           font=small_font, fill=(236, 203, 168))
    img.save(BASE / "og.png", "PNG")


def write_robots_and_sitemap():
    (BASE / "robots.txt").write_text(
        "User-agent: *\nAllow: /\nSitemap: %ssitemap.xml\n" % SITE_URL,
        encoding="utf-8",
    )
    today = chicago_today().isoformat()
    (BASE / "sitemap.xml").write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>%s</loc>
    <lastmod>%s</lastmod>
    <changefreq>daily</changefreq>
    <priority>1.0</priority>
  </url>
</urlset>
""" % (SITE_URL, today),
        encoding="utf-8",
    )


def event_jsonld(events):
    items = []
    for ev in events[:80]:
        item = {
            "@type": "Event",
            "name": ev.get("act"),
            "startDate": ev.get("date"),
            "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
            "eventStatus": "https://schema.org/EventScheduled",
            "location": {
                "@type": "Place",
                "name": ev.get("venue"),
                "address": ev.get("area"),
            },
            "url": ev.get("ticket") or SITE_URL,
        }
        if ev.get("price"):
            item["offers"] = {"@type": "Offer", "description": ev.get("price")}
        items.append(item)
    return {"@context": "https://schema.org", "@type": "ItemList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "item": item} for i, item in enumerate(items)
    ]}


def social_html():
    labels = {"x": "X", "instagram": "Instagram", "facebook": "Facebook"}
    links = []
    for key, label in labels.items():
        url = (SOCIAL.get(key) or "").strip()
        if url:
            links.append('<a href="%s" target="_blank" rel="noopener">%s</a>' % (html.escape(url), label))
    if links:
        return '<p class="social"><strong>Follow:</strong> ' + " · ".join(links) + "</p>"
    return '<p class="social muted">Social links (X, Instagram, Facebook) will appear here once the brand accounts are chosen.</p>'


def venue_footer(data, events):
    health = data.get("venue_health") or {}
    names = []
    for name in health:
        names.append(name)
    for ev in events:
        if ev.get("venue") and ev["venue"] not in names:
            names.append(ev["venue"])
    if not names:
        names = sorted({e.get("venue") for e in events if e.get("venue")})
    return ", ".join(html.escape(n) for n in names)


HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<meta name="description" content="__DESC__">
<meta name="theme-color" content="#7a3a14">
<link rel="canonical" href="__SITE__">
<link rel="icon" href="favicon.png" type="image/png">
<link rel="apple-touch-icon" href="apple-touch-icon.png">
<meta property="og:type" content="website">
<meta property="og:title" content="__TITLE__">
<meta property="og:description" content="__DESC__">
<meta property="og:url" content="__SITE__">
<meta property="og:image" content="__SITE__og.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="__TITLE__">
<meta name="twitter:description" content="__DESC__">
<meta name="twitter:image" content="__SITE__og.png">
<script type="application/ld+json">__JSONLD__</script>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,500;9..144,600;9..144,700;9..144,900&family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
:root{
  --bg:#f6f1e8; --card:#fffefb; --ink:#241d14; --muted:#7c7060;
  --line:#e7ddca; --line2:#efe7d6;
  --accent:#b0531f; --accent-d:#8a3d12; --accent2:#2f6b48; --accent3:#5a4a82;
  --gold:#dd9b53; --chip:#f1e8d7;
  --shadow:0 1px 2px rgba(60,40,15,.05),0 6px 18px rgba(60,40,15,.06);
  --shadow-h:0 2px 4px rgba(60,40,15,.07),0 14px 32px rgba(60,40,15,.12);
}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--ink);
  font-family:"Inter",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
  line-height:1.45;-webkit-font-smoothing:antialiased}
header.hero{position:relative;overflow:hidden;color:#fdf3e6;
  background:linear-gradient(165deg,#a8511f 0%,#7e3a14 48%,#532a10 100%);
  border-bottom:1px solid #43230d}
.hero svg.scene{position:absolute;left:0;right:0;bottom:-1px;width:100%;height:auto;display:block;z-index:1}
.hero-inner{position:relative;z-index:3;max-width:1000px;margin:0 auto;padding:34px 20px 78px}
.brandrow{display:flex;align-items:center;gap:13px}
.logo{flex:0 0 auto;width:46px;height:46px;display:grid;place-items:center;
  background:rgba(255,244,230,.12);border:1px solid rgba(255,244,230,.25);border-radius:13px}
.hero h1{margin:0;font-family:"Fraunces",Georgia,serif;font-weight:900;font-size:2.05rem;line-height:1.02}
.hero h1 .sub{display:block;font-size:1.05rem;font-weight:600;color:#f6d9bd;margin-top:3px}
.tagline{margin:15px 0 0;color:#f4dcc4;font-size:.98rem;max-width:640px}
.statrow{display:flex;flex-wrap:wrap;gap:8px;margin-top:17px}
.stat{display:inline-flex;align-items:center;gap:7px;background:rgba(255,244,230,.13);
  border:1px solid rgba(255,244,230,.22);padding:6px 13px;border-radius:999px;font-size:.83rem;font-weight:600}
.stat b{font-weight:800;color:#fff}
.updated{margin-top:14px;font-size:.79rem;color:#eccba8;display:flex;align-items:center;gap:6px}
.dot{width:7px;height:7px;border-radius:50%;background:#8fd6a3}
.socialtop{margin-top:12px;display:flex;gap:10px;flex-wrap:wrap}
.socialtop a,.socialtop span{color:#f6d9bd;font-size:.8rem;font-weight:600}
.wrap{max-width:1000px;margin:0 auto;padding:0 16px 70px}
.controls{position:sticky;top:0;z-index:30;margin:0 -16px;padding:13px 16px 11px;
  background:rgba(246,241,232,.92);backdrop-filter:blur(10px);border-bottom:1px solid var(--line)}
.searchwrap{position:relative}
.searchwrap svg{position:absolute;left:13px;top:50%;transform:translateY(-50%);opacity:.45}
.search{width:100%;padding:12px 14px 12px 40px;border:1px solid var(--line);border-radius:12px;
  font-size:1rem;background:var(--card);color:var(--ink);font-family:inherit}
.search:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px rgba(176,83,31,.13)}
.pillrow{display:flex;flex-wrap:wrap;gap:7px;margin-top:9px}
.pill{border:1px solid var(--line);background:var(--card);color:var(--muted);
  padding:6px 13px;border-radius:999px;font-size:.83rem;font-weight:600;cursor:pointer;font-family:inherit}
.pill.on{background:var(--ink);color:#fdf3e6;border-color:var(--ink)}
.pill.cat-Music.on{background:var(--accent);border-color:var(--accent)}
.pill.cat-Festival\/Market.on{background:var(--accent2);border-color:var(--accent2)}
.pill.cat-TheaterArts.on{background:var(--accent3);border-color:var(--accent3)}
.venueselect{width:100%;margin-top:9px;padding:10px 12px;border:1px solid var(--line);border-radius:12px;
  background:var(--card);color:var(--ink);font:inherit}
.label{font-size:.7rem;text-transform:uppercase;letter-spacing:.7px;color:#a4977f;margin:11px 4px 0;font-weight:700}
.count{margin:16px 4px 2px;font-size:.84rem;color:var(--muted);font-weight:600}
.daygroup{margin-top:14px}
.dayhead{position:sticky;top:150px;z-index:10;display:flex;align-items:center;gap:10px;
  background:linear-gradient(var(--bg),var(--bg) 70%,rgba(246,241,232,0));padding:10px 2px 8px}
.dayhead h2{margin:0;font-family:"Fraunces",Georgia,serif;font-weight:700;font-size:1.12rem;color:var(--accent-d)}
.dayhead .rule{flex:1;height:1px;background:var(--line)}
.wknd{color:#fff;background:var(--accent2);font-weight:700;font-size:.64rem;padding:3px 8px;border-radius:999px;text-transform:uppercase}
.card{position:relative;display:flex;gap:14px;align-items:flex-start;background:var(--card);
  border:1px solid var(--line);border-radius:14px;padding:14px 16px;margin-top:10px;box-shadow:var(--shadow)}
.card:target,.card.hl{border-color:var(--accent);box-shadow:var(--shadow-h)}
.card::before{content:"";position:absolute;left:0;top:14px;bottom:14px;width:4px;border-radius:0 4px 4px 0}
.card.c-Music::before{background:var(--accent)}
.card.c-FestivalMarket::before{background:var(--accent2)}
.card.c-TheaterArts::before{background:var(--accent3)}
.med{flex:0 0 auto;width:46px;height:46px;border-radius:12px;display:grid;place-items:center}
.med.c-Music{background:#f7e4d4;color:#a4480f}
.med.c-FestivalMarket{background:#daeede;color:#236b46}
.med.c-TheaterArts{background:#e6def3;color:#4a3a72}
.left{flex:0 0 auto;display:flex;flex-direction:column;align-items:center;gap:6px;width:46px}
.time{font-size:.72rem;color:var(--muted);font-weight:700;text-align:center}
.body{flex:1;min-width:0}
.act{font-family:"Fraunces",Georgia,serif;font-weight:600;font-size:1.12rem;margin:0 0 3px}
.act a{color:inherit;text-decoration:none}
.venue{font-size:.88rem;color:var(--muted)}
.tags{margin-top:9px;display:flex;flex-wrap:wrap;gap:7px;align-items:center}
.tag{font-size:.69rem;padding:3px 10px;border-radius:999px;font-weight:700}
.tag.Music{background:#f7e3d3;color:#8a3d12}
.tag.FestivalMarket{background:#d9ecdf;color:#1f5e3f}
.tag.TheaterArts{background:#e4def0;color:#4a3a72}
.price{font-size:.72rem;color:#6f6552;background:var(--chip);padding:3px 10px;border-radius:999px;font-weight:700}
.price.free{background:#dcefdc;color:#1d6a38}
.actions{margin-left:auto;display:flex;flex-wrap:wrap;gap:6px;position:relative}
.btn,.tix{font-size:.78rem;font-weight:700;color:var(--accent);text-decoration:none;
  border:1px solid #e6caae;padding:7px 11px;border-radius:9px;background:transparent;cursor:pointer;font-family:inherit}
.tix:hover,.btn:hover{background:var(--accent);color:#fff;border-color:var(--accent)}
.sharepop{position:absolute;right:0;top:calc(100% + 6px);background:#fff;border:1px solid var(--line);border-radius:10px;
  box-shadow:var(--shadow-h);padding:8px;display:none;z-index:8;min-width:160px}
.sharepop.open{display:block}
.sharepop button,.sharepop a{display:block;width:100%;text-align:left;border:0;background:none;padding:7px 8px;
  font:inherit;color:var(--ink);text-decoration:none;cursor:pointer;border-radius:7px}
.sharepop button:hover,.sharepop a:hover{background:var(--chip)}
.empty{text-align:center;color:var(--muted);padding:56px 14px}
.phase2{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin:28px 0 8px}
.phase2 .box{background:var(--card);border:1px dashed #d8cbb3;border-radius:14px;padding:16px}
.phase2 h3{margin:0 0 6px;font-family:"Fraunces",Georgia,serif}
.phase2 p{margin:0 0 10px;color:var(--muted);font-size:.88rem}
.phase2 input,.phase2 button{font:inherit;padding:8px 10px;border-radius:8px;border:1px solid var(--line)}
.phase2 button{background:#efe4d2;color:var(--muted);cursor:not-allowed}
footer{max-width:1000px;margin:0 auto;padding:28px 18px 56px;color:var(--muted);font-size:.79rem;
  border-top:1px solid var(--line);line-height:1.6}
footer strong{color:var(--ink)}
footer a{color:var(--accent)}
.muted{color:#9a8d7a}
@media(max-width:720px){.phase2{grid-template-columns:1fr}}
@media(max-width:560px){
  .hero-inner{padding:26px 18px 66px}
  .hero h1{font-size:1.62rem}
  .controls{position:static}
  .dayhead{top:0}
  .actions{margin-left:0}
}
</style>
</head>
<body>
<header class="hero">
  <svg class="scene" viewBox="0 0 1440 150" preserveAspectRatio="none" aria-hidden="true">
    <circle cx="1120" cy="70" r="46" fill="#f0b463" opacity=".55"/>
    <path d="M0 96 C 220 60 360 92 560 80 C 780 67 900 38 1120 56 C 1300 71 1380 86 1440 80 L1440 150 L0 150 Z" fill="#6e3413" opacity=".55"/>
    <path d="M0 128 C 240 110 420 132 660 126 C 900 120 1100 104 1340 120 C 1390 123 1420 126 1440 125 L1440 150 L0 150 Z" fill="#46210c"/>
  </svg>
  <div class="hero-inner">
    <div class="brandrow">
      <span class="logo" aria-hidden="true">
        <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="#fdf3e6" stroke-width="1.7"><path d="M9 18V5l11-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="17" cy="16" r="3"/></svg>
      </span>
      <h1>Boerne Live Music &amp; Events<span class="sub">Hill Country happenings, refreshed every morning</span></h1>
    </div>
    <p class="tagline">Live music, festivals &amp; markets, and theater across Boerne, Gruene &amp; New Braunfels, Comfort, and the northern San Antonio Hill Country.</p>
    <div class="statrow">
      <span class="stat"><b id="stEvents">__NEVENTS__</b> upcoming events</span>
      <span class="stat"><b>__NVENUES__</b> venues tracked</span>
      <span class="stat">next <b>__SPAN__</b> days</span>
    </div>
    <div class="updated"><span class="dot"></span> Updated daily · last refreshed __GEN__</div>
    <div class="socialtop">__SOCIAL_TOP__</div>
  </div>
</header>
<div class="wrap">
  <div class="controls">
    <div class="searchwrap">
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#7c7060" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/></svg>
      <input id="q" class="search" type="search" placeholder="Search acts, venues, towns…" autocomplete="off">
    </div>
    <div class="label">When</div>
    <div class="pillrow" id="when">
      <button class="pill on" data-when="upcoming">All upcoming</button>
      <button class="pill" data-when="today">Today</button>
      <button class="pill" data-when="weekend">This weekend</button>
      <button class="pill" data-when="week">Next 7 days</button>
    </div>
    <div class="label">Area</div>
    <div class="pillrow" id="area">
      <button class="pill on" data-area="all">All areas</button>
      <button class="pill" data-area="Boerne">Boerne</button>
      <button class="pill" data-area="Comfort">Comfort</button>
      <button class="pill" data-area="Gruene / New Braunfels">Gruene / New Braunfels</button>
      <button class="pill" data-area="Hill Country / N. San Antonio">Hill Country / N. SA</button>
    </div>
    <div class="label">Type</div>
    <div class="pillrow" id="cat">
      <button class="pill on" data-cat="all">All types</button>
      <button class="pill cat-Music" data-cat="Music">Music</button>
      <button class="pill cat-Festival/Market" data-cat="Festival/Market">Festivals &amp; Markets</button>
      <button class="pill cat-TheaterArts" data-cat="Theater/Arts">Theater &amp; Arts</button>
    </div>
    <div class="label">Venue</div>
    <select id="venue" class="venueselect" aria-label="Filter by venue"><option value="all">All venues</option></select>
  </div>
  <div class="count" id="count"></div>
  <div id="list"></div>
  <section class="phase2" id="phase2">
    <div class="box" id="email-signup">
      <h3>Email signup</h3>
      <p>Phase 2 placeholder: a weekly Hill Country digest will land here. The form is visible and inactive so the layout is ready to wire up.</p>
      <form onsubmit="return false">
        <input type="email" placeholder="you@example.com" disabled aria-label="Email address">
        <button type="button" disabled>Notify me</button>
      </form>
    </div>
    <div class="box" id="submit-event">
      <h3>Submit an event</h3>
      <p>Phase 2 placeholder: venues and promoters will be able to send listings here. This control is intentionally inactive for now.</p>
      <button type="button" disabled>Submit an event</button>
    </div>
  </section>
</div>
<footer>
  <p><strong>About:</strong> A community calendar auto-compiled each morning from venue calendars. Always confirm date, time &amp; tickets on the venue’s own page before heading out. Not affiliated with any venue.</p>
  <p><strong>Venues tracked:</strong> __VENUES__.</p>
  __SOCIAL_FOOT__
  <p id="srcline"></p>
</footer>
<script id="data" type="application/json">__DATA__</script>
<script>
const EVENTS = JSON.parse(document.getElementById('data').textContent);
const SITE = __SITE_JS__;
const state = {when:'upcoming', area:'all', cat:'all', venue:'all', q:''};
const $ = s=>document.querySelector(s);
const listEl=$('#list'), countEl=$('#count');
const ICONS = {
  Music:'<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M9 18V5l11-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="17" cy="16" r="3"/></svg>',
  FestivalMarket:'<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M3 9l1.5-5h15L21 9"/><path d="M4 9h16v11H4z"/></svg>',
  TheaterArts:'<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M3 5s2 3 6 3 6-3 6-3v5a6 6 0 0 1-12 0z"/></svg>'
};
function todayStr(){
  const d=new Date();
  return d.toLocaleDateString('en-CA',{timeZone:'America/Chicago'});
}
function parseD(s){const [y,m,d]=s.split('-').map(Number);return new Date(y,m-1,d);}
function fmtDay(s){return parseD(s).toLocaleDateString('en-US',{weekday:'long',month:'long',day:'numeric'});}
function isWeekend(s){const wd=parseD(s).getDay();return wd===5||wd===6||wd===0;}
function catClass(c){return c.replace(/[^A-Za-z]/g,'');}
function slug(ev){return (ev.date+'-'+ev.venue+'-'+ev.act).toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'').slice(0,80);}
function eventUrl(ev){return SITE+'#'+slug(ev);}
function weekendRange(){
  const now=new Date(); now.setHours(0,0,0,0);
  const wd=now.getDay();
  let start=new Date(now);
  if(wd===0){start.setDate(now.getDate()-2);}
  else if(wd===6){start.setDate(now.getDate()-1);}
  else if(wd<5){start.setDate(now.getDate()+(5-wd));}
  const end=new Date(start); end.setDate(start.getDate()+2);
  const f=d=>d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
  return [f(start),f(end)];
}
function passesWhen(ev){
  const t=todayStr();
  if(state.when==='upcoming') return ev.date>=t;
  if(state.when==='today') return ev.date===t;
  if(state.when==='week'){const e=new Date();e.setDate(e.getDate()+7);
    const es=e.toLocaleDateString('en-CA');
    return ev.date>=t && ev.date<=es;}
  if(state.when==='weekend'){const [a,b]=weekendRange();return ev.date>=a&&ev.date<=b;}
  return true;
}
function passes(ev){
  if(!passesWhen(ev)) return false;
  if(state.area!=='all' && ev.group!==state.area) return false;
  if(state.cat!=='all' && ev.category!==state.cat) return false;
  if(state.venue!=='all' && ev.venue!==state.venue) return false;
  if(state.q){const q=state.q.toLowerCase();
    if(!(ev.act+' '+ev.venue+' '+ev.area+' '+ev.group).toLowerCase().includes(q)) return false;}
  return true;
}
function icsStamp(date, time){
  const d=date.replace(/-/g,'');
  const m=(time||'').match(/(\d{1,2})(?::(\d{2}))?\s*(am|pm)/i);
  if(!m) return d;
  let h=parseInt(m[1],10); const min=m[2]||'00'; const ap=m[3].toLowerCase();
  if(ap==='pm' && h<12) h+=12; if(ap==='am' && h===12) h=0;
  return d+'T'+String(h).padStart(2,'0')+min+'00';
}
function downloadIcs(ev){
  const start=icsStamp(ev.date, ev.time);
  const body=['BEGIN:VCALENDAR','VERSION:2.0','PRODID:-//Boerne Events//EN','BEGIN:VEVENT',
    'DTSTART;TZID=America/Chicago:'+start,'SUMMARY:'+(ev.act||'').replace(/\n/g,' '),
    'LOCATION:'+(ev.venue||'')+(ev.area?'\, '+ev.area:''),'DESCRIPTION:'+(ev.ticket||SITE),
    'URL:'+(ev.ticket||SITE),'END:VEVENT','END:VCALENDAR'].join('\r\n');
  const blob=new Blob([body],{type:'text/calendar'});
  const a=document.createElement('a'); a.href=URL.createObjectURL(blob);
  a.download=slug(ev)+'.ics'; a.click(); URL.revokeObjectURL(a.href);
}
async function shareEvent(ev, btn){
  const url=eventUrl(ev);
  const payload={title:ev.act+' · '+ev.venue, text:ev.act+' at '+ev.venue+' on '+ev.date, url};
  if(navigator.share){ try{ await navigator.share(payload); return; }catch(e){ if(e && e.name==='AbortError') return; } }
  const pop=btn.closest('.card').querySelector('.sharepop');
  const already=pop && pop.classList.contains('open');
  document.querySelectorAll('.sharepop.open').forEach(p=>p.classList.remove('open'));
  if(pop && !already) pop.classList.add('open');
}
function copyLink(ev, btn){
  const url=eventUrl(ev);
  const done=()=>{ if(btn){ const old=btn.textContent; btn.textContent='Copied'; setTimeout(()=>btn.textContent=old,1200);} };
  if(navigator.clipboard) navigator.clipboard.writeText(url).then(done).catch(done);
  else { const i=document.createElement('input'); i.value=url; document.body.appendChild(i); i.select(); document.execCommand('copy'); i.remove(); done(); }
}
function render(){
  const rows=EVENTS.filter(passes);
  countEl.textContent = rows.length + (rows.length===1?' event':' events') + ' found';
  if(!rows.length){listEl.innerHTML='<div class="empty">No events match these filters.<br>Try widening the area or date range.</div>';return;}
  let h='', curDay='';
  for(const ev of rows){
    const cc=catClass(ev.category);
    const id=slug(ev);
    if(ev.date!==curDay){
      if(curDay!=='') h+='</div>';
      curDay=ev.date;
      h+='<div class="daygroup"><div class="dayhead"><h2>'+fmtDay(ev.date)+'</h2>'+
         (isWeekend(ev.date)?'<span class="wknd">Weekend</span>':'')+'<span class="rule"></span></div>';
    }
    const freeCls=(ev.price||'').toLowerCase().includes('free')?' free':'';
    const icon=ICONS[cc]||ICONS.Music;
    const shareX='https://twitter.com/intent/tweet?text='+encodeURIComponent(ev.act+' at '+ev.venue)+'&url='+encodeURIComponent(eventUrl(ev));
    const shareF='https://www.facebook.com/sharer/sharer.php?u='+encodeURIComponent(eventUrl(ev));
    h+='<article class="card c-'+cc+'" id="'+id+'">'+
        '<div class="left"><div class="med c-'+cc+'">'+icon+'</div>'+(ev.time?'<div class="time">'+esc(ev.time)+'</div>':'')+'</div>'+
        '<div class="body"><p class="act"><a href="#'+id+'">'+esc(ev.act)+'</a></p>'+
          '<div class="venue">'+esc(ev.venue)+' · '+esc(ev.area)+'</div>'+
          '<div class="tags"><span class="tag '+cc+'">'+esc(ev.category)+'</span>'+
            (ev.price?'<span class="price'+freeCls+'">'+esc(ev.price)+'</span>':'')+
            '<div class="actions">'+
              (ev.ticket?'<a class="tix" href="'+esc(ev.ticket)+'" target="_blank" rel="noopener">Details</a>':'')+
              '<button class="btn" data-ics="'+id+'">Add to calendar</button>'+
              '<button class="btn" data-share="'+id+'">Share</button>'+
              '<button class="btn" data-copy="'+id+'">Copy link</button>'+
              '<div class="sharepop" data-pop="'+id+'"><button data-copy="'+id+'">Copy link</button>'+
                '<a href="'+shareX+'" target="_blank" rel="noopener">Share to X</a>'+
                '<a href="'+shareF+'" target="_blank" rel="noopener">Share to Facebook</a></div>'+
            '</div>'+
          '</div></div></article>';
  }
  if(curDay!=='') h+='</div>';
  listEl.innerHTML=h;
  const hash=location.hash.slice(1);
  if(hash){const el=document.getElementById(hash); if(el){el.classList.add('hl'); el.scrollIntoView({block:'center'});}}
}
function esc(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function persist(){
  const p=new URLSearchParams();
  if(state.when!=='upcoming') p.set('when', state.when);
  if(state.area!=='all') p.set('area', state.area);
  if(state.cat!=='all') p.set('cat', state.cat);
  if(state.venue!=='all') p.set('venue', state.venue);
  if(state.q) p.set('q', state.q);
  const qs=p.toString();
  history.replaceState(null,'', location.pathname+(qs?'?'+qs:'')+location.hash);
}
function restore(){
  const p=new URLSearchParams(location.search);
  ['when','area','cat','venue','q'].forEach(k=>{ if(p.get(k)) state[k]=p.get(k); });
  $('#q').value=state.q||'';
  document.querySelectorAll('.pill').forEach(b=>{
    const key=['when','area','cat'].find(k=>b.dataset[k]!==undefined);
    if(!key) return;
    b.classList.toggle('on', b.dataset[key]===state[key]);
  });
  if([...venueSel.options].some(o=>o.value===state.venue)) venueSel.value=state.venue;
}
function wire(group,key){
  document.querySelectorAll('#'+group+' .pill').forEach(b=>{
    b.addEventListener('click',()=>{
      document.querySelectorAll('#'+group+' .pill').forEach(x=>x.classList.remove('on'));
      b.classList.add('on');
      state[key]=b.dataset[key]; persist(); render();
    });
  });
}
const venues=[...new Set(EVENTS.map(e=>e.venue).filter(Boolean))].sort();
const venueSel=$('#venue');
venues.forEach(v=>{
  const o=document.createElement('option');
  o.value=v; o.textContent=v; venueSel.appendChild(o);
});
venueSel.addEventListener('change',()=>{state.venue=venueSel.value; persist(); render();});
wire('when','when'); wire('area','area'); wire('cat','cat');
$('#q').addEventListener('input',e=>{state.q=e.target.value; persist(); render();});
document.addEventListener('click',e=>{
  const t=e.target.closest('[data-ics],[data-share],[data-copy]');
  if(!t){ if(!e.target.closest('.sharepop')) document.querySelectorAll('.sharepop.open').forEach(p=>p.classList.remove('open')); return; }
  const id=t.dataset.ics||t.dataset.share||t.dataset.copy;
  const ev=EVENTS.find(x=>slug(x)===id); if(!ev) return;
  if(t.dataset.ics) downloadIcs(ev);
  if(t.dataset.share) shareEvent(ev, t);
  if(t.dataset.copy) copyLink(ev, t);
});
$('#srcline').textContent='Sources include each venue\'s official calendar and ticketing pages. Data snapshot generated __GEN__.';
restore(); render();
</script>
</body>
</html>
"""


def social_top():
    labels = {"x": "X", "instagram": "Instagram", "facebook": "Facebook"}
    bits = []
    for key, label in labels.items():
        url = (SOCIAL.get(key) or "").strip()
        if url:
            bits.append('<a href="%s" target="_blank" rel="noopener">%s</a>' % (html.escape(url), label))
    return " ".join(bits)


def main():
    data = load_data()
    events = upcoming_events(data.get("events") or [])
    gen = data.get("generated", "")
    try:
        gen_disp = dt.datetime.fromisoformat(gen).strftime("%b %-d, %Y at %-I:%M %p")
    except Exception:
        gen_disp = gen
    tracked = list((data.get("venue_health") or {}).keys())
    venue_count = len(tracked) if tracked else len({e.get("venue", "") for e in events if e.get("venue")})
    span_days = (data.get("window") or {}).get("days") or 50
    for ev in events:
        ev["id"] = slugify(ev)

    write_favicon()
    write_og_image(len(events), venue_count)
    write_robots_and_sitemap()

    page = (HTML
            .replace("__TITLE__", html.escape(SITE_TITLE))
            .replace("__DESC__", html.escape(SITE_DESC))
            .replace("__SITE__", SITE_URL)
            .replace("__SITE_JS__", json.dumps(SITE_URL))
            .replace("__JSONLD__", json.dumps(event_jsonld(events), ensure_ascii=False))
            .replace("__DATA__", json.dumps(events, ensure_ascii=False))
            .replace("__GEN__", html.escape(gen_disp))
            .replace("__NEVENTS__", str(len(events)))
            .replace("__NVENUES__", str(venue_count))
            .replace("__SPAN__", str(span_days))
            .replace("__VENUES__", venue_footer(data, events))
            .replace("__SOCIAL_TOP__", social_top())
            .replace("__SOCIAL_FOOT__", social_html()))
    (BASE / "index.html").write_text(page, encoding="utf-8")
    print("Wrote index.html with", len(events), "upcoming events;", venue_count, "venues")


if __name__ == "__main__":
    main()
