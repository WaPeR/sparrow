"""Acceso a SQLite (un archivo, sin servidor de base de datos)."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from flask import current_app, g

from .timeutil import now_iso

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    platform TEXT NOT NULL CHECK (platform IN ('rss', 'youtube')),
    feed_url TEXT NOT NULL UNIQUE,
    template TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    baseline_done INTEGER NOT NULL DEFAULT 0,
    etag TEXT,
    last_modified TEXT,
    last_checked_at TEXT,
    last_success_at TEXT,
    last_error TEXT,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    next_check_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    guid TEXT NOT NULL,
    title TEXT NOT NULL,
    link TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    author TEXT NOT NULL DEFAULT '',
    image_url TEXT,
    published_at TEXT,
    status TEXT NOT NULL CHECK (status IN ('ignored', 'pending', 'opened', 'published', 'discarded')),
    post_text TEXT,
    first_seen_at TEXT NOT NULL,
    opened_at TEXT,
    published_at_manual TEXT,
    discarded_at TEXT,
    UNIQUE (source_id, guid)
);

CREATE INDEX IF NOT EXISTS idx_items_status ON items (status);
CREATE INDEX IF NOT EXISTS idx_items_source ON items (source_id);

CREATE TABLE IF NOT EXISTS logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    level TEXT NOT NULL,
    message TEXT NOT NULL,
    source_id INTEGER,
    item_id INTEGER
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def connect(path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def init_db(path: str | Path) -> None:
    conn = connect(path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = connect(current_app.config["DB_PATH"])
    return g.db


def close_db(_exc=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def log_event(
    db: sqlite3.Connection,
    level: str,
    message: str,
    *,
    source_id: int | None = None,
    item_id: int | None = None,
) -> None:
    """Añade una entrada al registro de actividad (no hace commit)."""
    db.execute(
        "INSERT INTO logs (ts, level, message, source_id, item_id) VALUES (?, ?, ?, ?, ?)",
        (now_iso(), level.upper(), message[:1000], source_id, item_id),
    )
    # Mantener el registro acotado (las 500 entradas más recientes).
    db.execute(
        "DELETE FROM logs WHERE id < (SELECT COALESCE(MAX(id), 0) FROM logs) - 499"
    )


def count_pending(db: sqlite3.Connection | None = None) -> int:
    db = db or get_db()
    row = db.execute(
        "SELECT COUNT(*) FROM items WHERE status IN ('pending', 'opened')"
    ).fetchone()
    return int(row[0]) if row else 0
