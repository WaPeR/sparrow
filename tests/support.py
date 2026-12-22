"""Utilidades compartidas por los tests."""
from __future__ import annotations

import html
import re

from publicarx.db import connect
from publicarx.posting import DEFAULT_TEMPLATES
from publicarx.timeutil import now_iso

PASSWORD = "clave-de-prueba"
CHANNEL_ID = "UC" + "a" * 22  # 24 caracteres: UC + 22

RSS_HEADER = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/">'
    "<channel><title>Blog de prueba</title><link>https://example.com</link>"
    "<description>Pruebas</description>"
)
RSS_FOOTER = "</channel></rss>"


def rss_item(
    title,
    link,
    guid,
    *,
    published="Tue, 22 Dec 2026 10:00:00 GMT",
    description="Resumen de prueba",
    extra="",
):
    return (
        "<item>"
        f"<title>{html.escape(title)}</title>"
        f"<link>{html.escape(link)}</link>"
        f'<guid isPermaLink="false">{html.escape(guid)}</guid>'
        f"<pubDate>{published}</pubDate>"
        f"<description>{html.escape(description)}</description>"
        f"{extra}"
        "</item>"
    )


def rss_bytes(items):
    return (RSS_HEADER + "".join(items) + RSS_FOOTER).encode("utf-8")


def extract_csrf(response) -> str:
    text = response.get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', text)
    assert match is not None, "No se encontró el campo csrf_token en la página"
    return match.group(1)


def get_csrf(client, path: str = "/") -> str:
    response = client.get(path)
    assert response.status_code == 200, f"GET {path} devolvió {response.status_code}"
    return extract_csrf(response)


def login(client, password: str = PASSWORD, next_url: str = ""):
    page = client.get("/login")
    assert page.status_code == 200
    token = extract_csrf(page)
    return client.post(
        "/login",
        data={"password": password, "csrf_token": token, "next": next_url},
    )


def insert_source(
    app,
    *,
    name="Blog",
    platform="rss",
    feed_url="https://example.com/feed.xml",
    template=None,
    enabled=1,
    baseline_done=0,
    next_check_at=None,
    etag=None,
    last_modified=None,
    last_error=None,
    failures=0,
    last_checked_at=None,
    last_success_at=None,
):
    db = connect(app.config["DB_PATH"])
    try:
        if template is None:
            template = DEFAULT_TEMPLATES[platform]
        now = now_iso()
        cursor = db.execute(
            """
            INSERT INTO sources
                (name, platform, feed_url, template, enabled, baseline_done, etag,
                 last_modified, last_checked_at, last_success_at, last_error,
                 consecutive_failures, next_check_at, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                name,
                platform,
                feed_url,
                template,
                enabled,
                baseline_done,
                etag,
                last_modified,
                last_checked_at,
                last_success_at,
                last_error,
                failures,
                next_check_at,
                now,
            ),
        )
        db.commit()
        return cursor.lastrowid
    finally:
        db.close()


def insert_item(
    app,
    source_id,
    *,
    guid="guid-1",
    title="Entrada de prueba",
    link="https://example.com/post-1",
    summary="Resumen",
    author="Autor",
    image_url=None,
    published_at="2026-12-20T10:00:00Z",
    status="pending",
    post_text="Texto de prueba\n\nhttps://example.com/post-1",
    first_seen_at=None,
    opened_at=None,
    published_at_manual=None,
    discarded_at=None,
):
    db = connect(app.config["DB_PATH"])
    try:
        cursor = db.execute(
            """
            INSERT INTO items
                (source_id, guid, title, link, summary, author, image_url,
                 published_at, status, post_text, first_seen_at, opened_at,
                 published_at_manual, discarded_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                source_id,
                guid,
                title,
                link,
                summary,
                author,
                image_url,
                published_at,
                status,
                post_text,
                first_seen_at or now_iso(),
                opened_at,
                published_at_manual,
                discarded_at,
            ),
        )
        db.commit()
        return cursor.lastrowid
    finally:
        db.close()


def fetch_item(app, item_id):
    db = connect(app.config["DB_PATH"])
    try:
        return db.execute(
            "SELECT i.*, s.name AS source_name, s.platform AS source_platform "
            "FROM items i JOIN sources s ON s.id = i.source_id WHERE i.id = ?",
            (item_id,),
        ).fetchone()
    finally:
        db.close()


def fetch_source(app, source_id):
    db = connect(app.config["DB_PATH"])
    try:
        return db.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
    finally:
        db.close()


def fetch_items(app, source_id=None, status=None):
    db = connect(app.config["DB_PATH"])
    try:
        sql = "SELECT * FROM items"
        clauses = []
        params = []
        if source_id is not None:
            clauses.append("source_id = ?")
            params.append(source_id)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY id"
        return db.execute(sql, params).fetchall()
    finally:
        db.close()


def fetch_logs(app):
    db = connect(app.config["DB_PATH"])
    try:
        return db.execute("SELECT * FROM logs ORDER BY id").fetchall()
    finally:
        db.close()
