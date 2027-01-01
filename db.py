"""SQLite locally; Postgres when DATABASE_URL is set (published host)."""
from __future__ import annotations

import json
import os
import pathlib
import sqlite3
import threading
from contextlib import contextmanager

BASE = pathlib.Path(__file__).parent
DATA_DIR = BASE / "data"
SQLITE_PATH = pathlib.Path(os.environ.get("HCB_SQLITE", str(DATA_DIR / "hillcountrybeat.db")))

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  slug TEXT UNIQUE NOT NULL,
  date TEXT NOT NULL,
  venue TEXT NOT NULL,
  area TEXT,
  group_name TEXT,
  category TEXT,
  act TEXT NOT NULL,
  time TEXT,
  ticket TEXT,
  source TEXT,
  price TEXT,
  description TEXT,
  origin TEXT NOT NULL DEFAULT 'scrape',
  status TEXT NOT NULL DEFAULT 'live',
  featured INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS venue_health (
  venue TEXT PRIMARY KEY,
  town TEXT,
  source_url TEXT,
  status TEXT,
  count INTEGER,
  last_ok TEXT,
  error TEXT
);
CREATE TABLE IF NOT EXISTS subscribers (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT UNIQUE NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS submissions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL,
  date TEXT NOT NULL,
  start_time TEXT,
  venue TEXT NOT NULL,
  town TEXT NOT NULL,
  category TEXT,
  price TEXT,
  ticket_url TEXT,
  description TEXT,
  submitter_email TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending',
  event_id INTEGER,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS inquiries (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  email TEXT NOT NULL,
  business TEXT,
  message TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value TEXT
);
CREATE TABLE IF NOT EXISTS slug_history (
  slug TEXT PRIMARY KEY,
  event_id INTEGER,
  canonical_slug TEXT,
  redirect_to TEXT,
  venue TEXT,
  town TEXT,
  date TEXT,
  act TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS venue_page_state (
  slug TEXT PRIMARY KEY,
  venue TEXT NOT NULL,
  content_hash TEXT NOT NULL,
  lastmod TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_date ON events(date);
CREATE INDEX IF NOT EXISTS idx_events_status ON events(status);
CREATE INDEX IF NOT EXISTS idx_submissions_status ON submissions(status);
CREATE INDEX IF NOT EXISTS idx_slug_history_canonical ON slug_history(canonical_slug);
"""

PG_SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
  id SERIAL PRIMARY KEY,
  slug TEXT UNIQUE NOT NULL,
  date TEXT NOT NULL,
  venue TEXT NOT NULL,
  area TEXT,
  group_name TEXT,
  category TEXT,
  act TEXT NOT NULL,
  time TEXT,
  ticket TEXT,
  source TEXT,
  price TEXT,
  description TEXT,
  origin TEXT NOT NULL DEFAULT 'scrape',
  status TEXT NOT NULL DEFAULT 'live',
  featured INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS venue_health (
  venue TEXT PRIMARY KEY,
  town TEXT,
  source_url TEXT,
  status TEXT,
  count INTEGER,
  last_ok TEXT,
  error TEXT
);
CREATE TABLE IF NOT EXISTS subscribers (
  id SERIAL PRIMARY KEY,
  email TEXT UNIQUE NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS submissions (
  id SERIAL PRIMARY KEY,
  title TEXT NOT NULL,
  date TEXT NOT NULL,
  start_time TEXT,
  venue TEXT NOT NULL,
  town TEXT NOT NULL,
  category TEXT,
  price TEXT,
  ticket_url TEXT,
  description TEXT,
  submitter_email TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending',
  event_id INTEGER,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS inquiries (
  id SERIAL PRIMARY KEY,
  name TEXT NOT NULL,
  email TEXT NOT NULL,
  business TEXT,
  message TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value TEXT
);
CREATE TABLE IF NOT EXISTS slug_history (
  slug TEXT PRIMARY KEY,
  event_id INTEGER,
  canonical_slug TEXT,
  redirect_to TEXT,
  venue TEXT,
  town TEXT,
  date TEXT,
  act TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS venue_page_state (
  slug TEXT PRIMARY KEY,
  venue TEXT NOT NULL,
  content_hash TEXT NOT NULL,
  lastmod TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_date ON events(date);
CREATE INDEX IF NOT EXISTS idx_events_status ON events(status);
CREATE INDEX IF NOT EXISTS idx_submissions_status ON submissions(status);
CREATE INDEX IF NOT EXISTS idx_slug_history_canonical ON slug_history(canonical_slug);
"""

_lock = threading.Lock()
_sqlite = None
_pg = None


def normalize_database_url(url: str | None = None) -> str:
    """Accept Render/Heroku postgres:// URLs and SQLAlchemy-style driver prefixes."""
    raw = (url if url is not None else os.environ.get("DATABASE_URL") or "").strip()
    if not raw:
        return ""
    replacements = (
        ("postgres://", "postgresql://"),
        ("postgresql+psycopg://", "postgresql://"),
        ("postgresql+psycopg2://", "postgresql://"),
        ("postgresql+asyncpg://", "postgresql://"),
    )
    for prefix, replacement in replacements:
        if raw.startswith(prefix):
            return replacement + raw[len(prefix):]
    return raw


def database_url() -> str:
    return normalize_database_url()


def using_postgres() -> bool:
    url = database_url()
    return url.startswith("postgresql://") or url.startswith("postgres://")


def _adapt(sql: str) -> str:
    if using_postgres():
        return sql.replace("?", "%s")
    return sql


def connect():
    global _sqlite, _pg
    if using_postgres():
        import psycopg
        from psycopg.rows import dict_row
        if _pg is None or _pg.closed:
            _pg = psycopg.connect(database_url(), row_factory=dict_row)
            _pg.autocommit = False
        return _pg
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    sqlite_path = pathlib.Path(os.environ.get("HCB_SQLITE", str(SQLITE_PATH)))
    if _sqlite is None:
        sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        _sqlite = sqlite3.connect(str(sqlite_path), check_same_thread=False)
        _sqlite.row_factory = sqlite3.Row
        _sqlite.execute("PRAGMA foreign_keys = ON")
        _sqlite.execute("PRAGMA journal_mode = WAL")
    return _sqlite


def reset_connections():
    try:
        import venues
        venues._page_state_ready = False
    except Exception:
        pass
    global _sqlite, _pg
    if _sqlite is not None:
        try:
            _sqlite.close()
        except Exception:
            pass
        _sqlite = None
    if _pg is not None:
        try:
            _pg.close()
        except Exception:
            pass
        _pg = None


@contextmanager
def tx():
    with _lock:
        conn = connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise


def init_db():
    with tx() as conn:
        script = PG_SCHEMA if using_postgres() else SCHEMA
        if using_postgres():
            with conn.cursor() as cur:
                for statement in script.split(";"):
                    sql = statement.strip()
                    if sql:
                        cur.execute(sql)
        else:
            conn.executescript(script)


def ping() -> bool:
    """Return True when the configured database answers a trivial query."""
    try:
        row = query_one("SELECT 1 AS ok")
    except Exception:
        reset_connections()
        row = query_one("SELECT 1 AS ok")
    if not row:
        raise RuntimeError("database ping failed")
    return True


def execute(sql, params=()):
    with tx() as conn:
        cur = conn.execute(_adapt(sql), params)
        return cur


def query(sql, params=()):
    with _lock:
        conn = connect()
        cur = conn.execute(_adapt(sql), params)
        rows = cur.fetchall()
        if using_postgres():
            return [dict(r) for r in rows]
        return [dict(r) for r in rows]


def query_one(sql, params=()):
    rows = query(sql, params)
    return rows[0] if rows else None


def set_meta(key, value):
    execute(
        "INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value if isinstance(value, str) else json.dumps(value)),
    )


def get_meta(key, default=None):
    row = query_one("SELECT value FROM meta WHERE key = ?", (key,))
    return row["value"] if row else default
