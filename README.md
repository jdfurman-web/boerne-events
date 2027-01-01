# Hill Country Beat

Public local events calendar for the Texas Hill Country: Boerne, Comfort, Luckenbach, Fredericksburg, Gruene / New Braunfels, Helotes, Bandera, and North San Antonio.

Site: [hillcountrybeat.com](https://hillcountrybeat.com) · [X](https://x.com/HillCountryBeat) (`@HillCountryBeat`) · [Facebook](https://www.facebook.com/HillCountryBeat) · [Instagram](https://www.instagram.com/hillcountrybeat) (`@hillcountrybeat`)

Contact: [info@hillcountrybeat.com](mailto:info@hillcountrybeat.com)

This repository is the canonical Hill Country Beat v2 app: FastAPI + Jinja2, SQLite locally, and Postgres on Render.

## Deploy on Render

Use the Blueprint in [`render.yaml`](render.yaml):

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/jdfurman-web/boerne-events)

The Blueprint provisions:

- Web service `hillcountrybeat` (Python, starter plan, auto-deploy from `main`)
- Managed Postgres `hillcountrybeat-db`
- Health checks at `/health`
- `DATABASE_URL`, generated `ADMIN_TOKEN`, `SITE_URL`, `PYTHON_VERSION=3.12.8`, and `TZ=America/Chicago`
- Optional beehiiv secrets `BEEHIIV_API_KEY` and `BEEHIIV_PUBLICATION_ID` (`sync: false`, so Blueprint deploys do not overwrite values set in the Render dashboard)
- Optional Cloudflare Web Analytics token `CF_BEACON_TOKEN` (set in the Render dashboard; leave unset to omit the beacon)

On first boot the app creates tables and seeds events from `events.json` when the events table is empty. No manual migrate or seed command is required.

## Newsletter signups

`POST /subscribe` still validates the email, rejects the honeypot field, and stores `(email, created_at)` in Postgres or SQLite. When both `BEEHIIV_API_KEY` and `BEEHIIV_PUBLICATION_ID` are set, each valid signup is also posted to the beehiiv v2 Subscriptions API. Missing env vars skip the beehiiv call. A beehiiv timeout or error is logged and does not change the local save or the user redirect.

## Stack

- FastAPI + Jinja2 server-rendered HTML
- SQLite locally (`data/hillcountrybeat.db`)
- Postgres when `DATABASE_URL` is set (`postgres://` and `postgresql://` are both accepted)
- Pure-Python scraper for the tracked Hill Country venues
- Read-only upcoming feed at [`/events.json`](https://hillcountrybeat.com/events.json)
- The homepage lists the first 60 upcoming events, with crawlable pages at `/?page=N` and `/upcoming/page/N`
- Public HTML and feeds are cached in process and at the HTTP layer until the next data refresh
- Artist pages stay public while the calendar has an upcoming show at a covered Hill Country venue, or a show in the last 90 Chicago days. Otherwise `/artists/<slug>` returns 404 with `noindex` until a local show appears again. Optional `data/artist_visibility.json` can `force_hide` or `force_show` a slug.

## Run locally

```bash
python3 -m pip install -r requirements.txt
export ADMIN_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
export DISABLE_SCHEDULER=1
# Optional: sync Thursday-list signups to beehiiv
# export BEEHIIV_API_KEY="..."
# export BEEHIIV_PUBLICATION_ID="pub_..."
# Optional: Cloudflare Web Analytics (cookieless JS beacon)
# export CF_BEACON_TOKEN="..."
python3 -m uvicorn app:app --host 127.0.0.1 --port 8765 --workers 1
```

Open http://127.0.0.1:8765. `/admin` stays locked (HTTP 503) until `ADMIN_TOKEN` is set.

`BEEHIIV_API_KEY` is the beehiiv API bearer token. `BEEHIIV_PUBLICATION_ID` is the publication id used in `/v2/publications/{id}/subscriptions`. Leave either unset to keep signups local-only.

`CF_BEACON_TOKEN` is the Cloudflare Web Analytics site token. When it is set, pages include the manual JS beacon before `</body>`. Leave it unset to omit the beacon entirely. DNS is on Squarespace and the app is hosted on Render, so automatic Cloudflare injection is not available.

## Refresh

A background job inside the web service runs the scraper once a day at 6:00 AM America/Chicago. It is skipped during `pytest` and when `DISABLE_SCHEDULER=1`. A scrape error is logged and does not stop the site; if a venue feed fails, unexpired rows from the last good scrape are kept.
After each deploy the scrapers also run about 20 seconds after startup, unless `last_refresh` is less than `STARTUP_REFRESH_MIN_AGE_MIN` minutes old (default 60) or `DISABLE_STARTUP_REFRESH=1`.

Manual refresh:

```bash
python3 scraper.py
```

Or use **Refresh Scrapers** in `/admin`, or `POST /internal/refresh` with `X-Admin-Token`.

## Tests

```bash
python3 -m pytest -q
```

## Domain

Point `hillcountrybeat.com` at the Render service. Add 301 redirects from `boernebeat.com` and `goboerne.com` to `https://hillcountrybeat.com`.
