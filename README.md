# Hill Country Beat

Public local events calendar for the Texas Hill Country: Boerne, Comfort, Gruene / New Braunfels, Helotes, and North San Antonio.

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

On first boot the app creates tables and seeds events from `events.json` when the events table is empty. No manual migrate or seed command is required.

## Stack

- FastAPI + Jinja2 server-rendered HTML
- SQLite locally (`data/hillcountrybeat.db`)
- Postgres when `DATABASE_URL` is set (`postgres://` and `postgresql://` are both accepted)
- Pure-Python scraper for the tracked Hill Country venues
- Read-only upcoming feed at [`/events.json`](https://hillcountrybeat.com/events.json)

## Run locally

```bash
python3 -m pip install -r requirements.txt
export ADMIN_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
export DISABLE_SCHEDULER=1
python3 -m uvicorn app:app --host 127.0.0.1 --port 8765
```

Open http://127.0.0.1:8765. `/admin` stays locked (HTTP 503) until `ADMIN_TOKEN` is set.

## Refresh

A background job inside the web service runs the scraper once a day at 6:00 AM America/Chicago. It is skipped during `pytest` and when `DISABLE_SCHEDULER=1`. A scrape error is logged and does not stop the site; if a venue feed fails, unexpired rows from the last good scrape are kept.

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
