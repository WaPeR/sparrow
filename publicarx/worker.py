"""Vigilancia de fuentes en segundo plano y creación de borradores."""
from __future__ import annotations

import threading
from datetime import datetime, timedelta

from flask import current_app

from . import feeds, posting
from .db import get_db, log_event
from .i18n import t
from .notify import notify_new_drafts
from .timeutil import to_iso, utcnow

RSS_INTERVAL_SECONDS = 300
YOUTUBE_INTERVAL_SECONDS = 900
RETRY_BASE_SECONDS = 60
RETRY_MAX_SECONDS = 6 * 3600
POLL_INTERVAL_SECONDS = 3
MAX_ENTRIES_PER_CHECK = 50

_INSERT_ITEM_SQL = """
INSERT OR IGNORE INTO items
    (source_id, guid, title, link, summary, author, image_url, published_at,
     status, post_text, first_seen_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


def interval_for(platform: str) -> int:
    return YOUTUBE_INTERVAL_SECONDS if platform == "youtube" else RSS_INTERVAL_SECONDS


def retry_delay(failures: int) -> int:
    failures = max(1, int(failures))
    return min(RETRY_BASE_SECONDS * (2 ** (failures - 1)), RETRY_MAX_SECONDS)


def build_post_text(source, item: dict) -> str:
    values = {
        "title": item.get("title") or "",
        "link": item.get("link") or "",
        "summary": item.get("summary") or "",
        "author": item.get("author") or "",
        "published": (item.get("published_at") or "")[:10],
        "source": source["name"],
    }
    return posting.compose_post(source["template"], values)


def _record_failure(db, source, message: str, now: datetime) -> None:
    failures = int(source["consecutive_failures"] or 0) + 1
    next_at = now + timedelta(seconds=retry_delay(failures))
    short = str(message)[:300]
    db.execute(
        """
        UPDATE sources
           SET last_checked_at = ?, last_error = ?, consecutive_failures = ?, next_check_at = ?
         WHERE id = ?
        """,
        (to_iso(now), short, failures, to_iso(next_at), source["id"]),
    )
    log_event(
        db,
        "ERROR",
        t("Error al comprobar la fuente: {error}", error=short),
        source_id=source["id"],
    )
    db.commit()


def _insert_item(db, source_id: int, item: dict, status: str, *, post_text=None, now: datetime):
    cursor = db.execute(
        _INSERT_ITEM_SQL,
        (
            source_id,
            item["guid"],
            item["title"],
            item["link"],
            item.get("summary") or "",
            item.get("author") or "",
            item.get("image_url"),
            item.get("published_at") or to_iso(now),
            status,
            post_text,
            to_iso(now),
        ),
    )
    return cursor


def process_source(source_id: int, now: datetime | None = None) -> None:
    """Comprueba una fuente y crea borradores para las entradas nuevas."""
    cfg = current_app.config
    now = now or utcnow()
    now_s = to_iso(now)
    db = get_db()
    source = db.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
    if source is None:
        return

    interval = interval_for(source["platform"])
    try:
        result = feeds.fetch_feed(
            source["feed_url"],
            etag=source["etag"],
            last_modified=source["last_modified"],
            timeout=cfg["FEED_TIMEOUT"],
            max_bytes=cfg["MAX_FEED_BYTES"],
        )
    except feeds.FeedError as exc:
        _record_failure(db, source, str(exc), now)
        return
    except Exception as exc:  # noqa: BLE001 - una fuente no debe tumbar el worker
        _record_failure(
            db, source, t("Error inesperado al leer el feed: {error}", error=exc), now
        )
        return

    if result.not_modified:
        db.execute(
            """
            UPDATE sources
               SET last_checked_at = ?, last_success_at = ?, last_error = NULL,
                   consecutive_failures = 0, next_check_at = ?,
                   etag = COALESCE(?, etag), last_modified = COALESCE(?, last_modified)
             WHERE id = ?
            """,
            (now_s, now_s, to_iso(now + timedelta(seconds=interval)), result.etag, result.last_modified, source["id"]),
        )
        db.commit()
        return

    try:
        entries = feeds.parse_entries(result.body)[:MAX_ENTRIES_PER_CHECK]
    except feeds.FeedError as exc:
        _record_failure(db, source, str(exc), now)
        return
    except Exception as exc:  # noqa: BLE001
        _record_failure(
            db, source, t("Error inesperado al interpretar el feed: {error}", error=exc), now
        )
        return

    baseline = not bool(source["baseline_done"])
    new_items: list[dict] = []
    try:
        if baseline:
            inserted = 0
            for entry in entries:
                item = feeds.entry_to_item(entry)
                if not item:
                    continue
                if _insert_item(db, source["id"], item, "ignored", now=now).rowcount:
                    inserted += 1
            log_event(
                db,
                "INFO",
                t(
                    "Línea base registrada: {n} entrada(s) actuales; no se crearán borradores de lo ya publicado.",
                    n=inserted,
                ),
                source_id=source["id"],
            )
        else:
            # De la más antigua a la más reciente para que los avisos sigan el orden.
            for entry in reversed(entries):
                item = feeds.entry_to_item(entry)
                if not item:
                    continue
                if not item.get("published_at"):
                    item["published_at"] = now_s
                post_text = build_post_text(source, item)
                cursor = _insert_item(db, source["id"], item, "pending", post_text=post_text, now=now)
                if cursor.rowcount:
                    new_items.append(
                        {
                            "id": cursor.lastrowid,
                            "source_name": source["name"],
                            "platform": source["platform"],
                            "title": item["title"],
                            "link": item["link"],
                            "post_text": post_text,
                        }
                    )
            if new_items:
                log_event(
                    db,
                    "INFO",
                    t(
                        "{n} borrador(es) nuevo(s) creado(s) para revisar.",
                        n=len(new_items),
                    ),
                    source_id=source["id"],
                )
        db.execute(
            """
            UPDATE sources
               SET baseline_done = 1, etag = ?, last_modified = ?, last_checked_at = ?,
                   last_success_at = ?, last_error = NULL, consecutive_failures = 0,
                   next_check_at = ?
             WHERE id = ?
            """,
            (
                result.etag,
                result.last_modified,
                now_s,
                now_s,
                to_iso(now + timedelta(seconds=interval)),
                source["id"],
            ),
        )
        db.commit()
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        _record_failure(
            db, source, t("Error al guardar los borradores: {error}", error=exc), now
        )
        return

    if new_items:
        try:
            notify_new_drafts(new_items)
        except Exception:  # noqa: BLE001 - los avisos son opcionales
            current_app.logger.exception("Fallo inesperado al enviar avisos")


def process_due_sources(now: datetime | None = None) -> int:
    """Procesa las fuentes activas cuya próxima comprobación ya toca."""
    now = now or utcnow()
    db = get_db()
    rows = db.execute(
        """
        SELECT id FROM sources
         WHERE enabled = 1
           AND (next_check_at IS NULL OR next_check_at <= ?)
         ORDER BY COALESCE(next_check_at, '') ASC, id ASC
        """,
        (to_iso(now),),
    ).fetchall()
    for row in rows:
        process_source(row["id"], now=now)
    return len(rows)


def start_worker(app, stop_event: threading.Event | None = None):
    """Arranca el hilo de vigilancia. Devuelve (evento_de_parada, hilo)."""
    stop = stop_event or threading.Event()

    def loop() -> None:
        while not stop.is_set():
            try:
                with app.app_context():
                    process_due_sources()
            except Exception:  # noqa: BLE001
                app.logger.exception("Error en el bucle de vigilancia")
                if stop.wait(5):
                    break
                continue
            if stop.wait(POLL_INTERVAL_SECONDS):
                break

    thread = threading.Thread(target=loop, name="sparrow-worker", daemon=True)
    thread.start()
    return stop, thread


def create_test_draft(source_id: int, now: datetime | None = None) -> tuple[int | None, str, bool]:
    """Comprueba la fuente al momento y garantiza un borrador con su última entrada.

    Devuelve (item_id, mensaje, ok). No lanza excepciones de red.
    """
    cfg = current_app.config
    now = now or utcnow()
    now_s = to_iso(now)
    db = get_db()
    source = db.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
    if source is None:
        return None, t("La fuente no existe."), False

    try:
        result = feeds.fetch_feed(
            source["feed_url"],
            etag=None,
            last_modified=None,
            timeout=cfg["FEED_TIMEOUT"],
            max_bytes=cfg["MAX_FEED_BYTES"],
        )
        entries = feeds.parse_entries(result.body)[:MAX_ENTRIES_PER_CHECK]
    except feeds.FeedError as exc:
        log_event(
            db,
            "WARN",
            t("Prueba manual fallida: {error}", error=exc),
            source_id=source["id"],
        )
        db.commit()
        return None, t("No se pudo leer el feed: {error}", error=exc), False
    except Exception as exc:  # noqa: BLE001
        log_event(
            db,
            "WARN",
            t("Prueba manual fallida: {error}", error=exc),
            source_id=source["id"],
        )
        db.commit()
        return None, t("No se pudo leer el feed: {error}", error=exc), False

    if not entries:
        return None, t("El feed no contiene entradas."), False

    candidates = []
    for entry in entries:
        item = feeds.entry_to_item(entry)
        if item:
            candidates.append(item)
    if not candidates:
        return None, t("La última entrada no tiene título ni enlace utilizables."), False

    # La entrada más reciente por fecha; si el feed no trae fechas, la primera.
    # (Algunos feeds ordenan de la más antigua a la más nueva).
    newest = candidates[0]
    best_date = newest.get("published_at") or ""
    for item in candidates[1:]:
        candidate_date = item.get("published_at") or ""
        if candidate_date > best_date:
            newest, best_date = item, candidate_date
    if not newest.get("published_at"):
        newest["published_at"] = now_s
    post_text = build_post_text(source, newest)
    interval = interval_for(source["platform"])
    message = t("Borrador de prueba creado con la última entrada del feed.")

    try:
        # El resto de entradas actuales se registran como línea base para que el
        # vigilante no las convierta en borradores más adelante.
        for other in candidates:
            if other is newest:
                continue
            _insert_item(db, source["id"], other, "ignored", now=now)
        existing = db.execute(
            "SELECT * FROM items WHERE source_id = ? AND guid = ?",
            (source["id"], newest["guid"]),
        ).fetchone()
        if existing is not None:
            item_id = existing["id"]
            if existing["status"] in ("pending", "opened"):
                message = t("La última entrada ya tiene un borrador; no se ha duplicado.")
            else:
                db.execute(
                    """
                    UPDATE items
                       SET status = 'pending', post_text = ?, opened_at = NULL,
                           published_at_manual = NULL, discarded_at = NULL
                     WHERE id = ?
                    """,
                    (post_text, item_id),
                )
                log_event(
                    db,
                    "INFO",
                    t(
                        "Borrador de prueba creado a partir de: {title}",
                        title=newest["title"][:120],
                    ),
                    source_id=source["id"],
                    item_id=item_id,
                )
        else:
            cursor = _insert_item(db, source["id"], newest, "pending", post_text=post_text, now=now)
            item_id = cursor.lastrowid
            log_event(
                db,
                "INFO",
                t(
                    "Borrador de prueba creado a partir de: {title}",
                    title=newest["title"][:120],
                ),
                source_id=source["id"],
                item_id=item_id,
            )
        db.execute(
            """
            UPDATE sources
               SET baseline_done = 1, etag = ?, last_modified = ?, last_checked_at = ?,
                   last_success_at = ?, last_error = NULL, consecutive_failures = 0,
                   next_check_at = ?
             WHERE id = ?
            """,
            (
                result.etag,
                result.last_modified,
                now_s,
                now_s,
                to_iso(now + timedelta(seconds=interval)),
                source["id"],
            ),
        )
        db.commit()
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        return None, t("No se pudo guardar el borrador de prueba: {error}", error=exc), False
    return item_id, message, True
