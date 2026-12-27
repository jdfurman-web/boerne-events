# Go-live setup — Boerne Area Events page

**One-time, ~10 minutes, no coding.** After this, the page lives at a public URL and rebuilds itself every morning at 6 AM Central.

---

## Step 1 — Create a free GitHub account
Go to **github.com** → Sign up. Pick a username — it becomes part of your web address.

## Step 2 — Make the repository
Top-right **+** → **New repository**.
- **Name:** `boerne-events`
- **Public** (required for free Pages)
- Don't add a README (we have the files)
- **Create repository**

## Step 3 — Upload the files
On the empty repo page: **uploading an existing file**.
Drag in the project files, including `scraper.py`, `build_site.py`, `requirements.txt`, and the `.github` folder.

Click **Commit changes**.

## Step 4 — Turn on GitHub Pages
Repo **Settings** → **Pages** (left sidebar).
- **Source:** Deploy from a branch
- **Branch:** `main` / `/(root)` → **Save**

The page goes live at:
**`https://<your-username>.github.io/boerne-events/`**

## Step 5 — Confirm the daily refresh
Repo **Actions** tab → **"Daily events refresh."** Click it → **Run workflow** to test it now. Green check = it scraped the venues, rebuilt the page, and published.

---

## What runs automatically
Every morning the workflow installs Python dependencies, runs `pytest`, scrapes each venue with `scraper.py`, and rebuilds the public page with `build_site.py`. There is no hand-curated JSON list and no LLM refresh step.
