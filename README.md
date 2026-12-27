# Boerne Area Live Music & Events

A daily-updated, shareable web calendar of live music, festivals & markets, and theater across **Boerne, Gruene/New Braunfels, Comfort, and the northern San Antonio Hill Country**.

**Live site:** https://jdfurman-web.github.io/boerne-events/

**To publish it, see [SETUP.md](SETUP.md).**

## How it works
| File | Role |
|------|------|
| `index.html` | The public page (search, filters, share links, add-to-calendar). |
| `events.json` | Current event data plus `venue_health` metadata. Rebuilt daily. |
| `scraper.py` | Pure-Python scraper for every tracked venue. If one source fails, unexpired rows from the previous `events.json` are kept. |
| `build_site.py` | Renders `events.json` → `index.html`, plus `robots.txt`, `sitemap.xml`, favicon, and `og.png`. |
| `.github/workflows/daily.yml` | Runs tests, the scraper, and the site build every morning (6 AM CT). |

## Run it locally
```bash
pip install -r requirements.txt
pytest -q
python scraper.py && python build_site.py
open index.html
```

## Adding a venue
Add a deterministic iCal, JSON, or HTML parser in `scraper.py`. Skip sources that need a browser, sit behind a bot wall, or mix in civic/library filler.

## Notes
- Window: today through +50 days, America/Chicago.
- Always verify date/time/tickets on the venue's own page before going out — lineups change.
- Not affiliated with any venue. Community resource.
