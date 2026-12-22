"""Rutas web de Sparrow."""
from __future__ import annotations

import hmac
import secrets
import sqlite3
import time
from collections import deque
from functools import wraps
from urllib.parse import urlsplit

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from . import feeds, posting, worker
from .db import get_db, log_event
from .i18n import LANGUAGE_COOKIE, SUPPORTED_LANGUAGES, normalize_language, t
from .timeutil import now_iso

bp = Blueprint("main", __name__)

MAX_STORED_TEXT = 2000
LOGIN_WINDOW_SECONDS = 600
LOGIN_MAX_FAILURES = 10


# ---------------------------------------------------------------------------
# Autenticación y CSRF
# ---------------------------------------------------------------------------


def csrf_token() -> str:
    token = session.get("_csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf"] = token
    return token


@bp.before_app_request
def verify_csrf():
    if request.method == "POST":
        expected = session.get("_csrf")
        supplied = request.form.get("csrf_token", "")
        if not expected or not supplied or not hmac.compare_digest(str(expected), str(supplied)):
            abort(
                400,
                description=t("Token de seguridad inválido o caducado. Recarga la página e inténtalo de nuevo."),
            )


def _safe_next(value) -> str:
    """Solo permite redirecciones internas relativas."""
    if not value or not isinstance(value, str):
        return url_for("main.dashboard")
    value = value.strip()
    if not value.startswith("/") or value.startswith("//") or value.startswith("/\\"):
        return url_for("main.dashboard")
    parsed = urlsplit(value)
    if parsed.scheme or parsed.netloc:
        return url_for("main.dashboard")
    return value


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("authenticated"):
            next_url = request.full_path if request.query_string else request.path
            return redirect(url_for("main.login", next=next_url))
        return view(*args, **kwargs)

    return wrapped


@bp.route("/login", methods=["GET", "POST"])
def login():
    next_value = request.values.get("next") or ""
    if session.get("authenticated"):
        return redirect(_safe_next(next_value))

    error = None
    status = 200
    if request.method == "POST":
        failures = current_app.extensions["login_failures"]
        lock = current_app.extensions["login_lock"]
        ip = request.remote_addr or "desconocida"
        now = time.monotonic()
        with lock:
            queue = failures.setdefault(ip, deque())
            while queue and now - queue[0] > LOGIN_WINDOW_SECONDS:
                queue.popleft()
            blocked = len(queue) >= LOGIN_MAX_FAILURES
        if blocked:
            error = t("Demasiados intentos fallidos. Espera unos minutos antes de volver a intentarlo.")
            status = 429
        else:
            supplied = (request.form.get("password") or "").encode("utf-8")
            expected = str(current_app.config["PASSWORD"]).encode("utf-8")
            if supplied and hmac.compare_digest(supplied, expected):
                with lock:
                    failures.pop(ip, None)
                target = _safe_next(next_value)
                session.clear()
                session["authenticated"] = True
                session.permanent = True
                return redirect(target)
            with lock:
                queue.append(now)
            error = t("Contraseña incorrecta.")
            status = 401

    return render_template("login.html", error=error, next=next_value), status


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("main.login"))


@bp.get("/language/<lang>")
def set_language(lang: str):
    code = normalize_language(lang)
    if code not in SUPPORTED_LANGUAGES:
        abort(404)
    response = redirect(_safe_next(request.args.get("next")))
    response.set_cookie(
        LANGUAGE_COOKIE,
        code,
        max_age=365 * 24 * 60 * 60,
        path="/",
        httponly=True,
        samesite="Lax",
        secure=bool(current_app.config.get("SESSION_COOKIE_SECURE", False)),
    )
    # Se guarda también en la base de datos para que el worker y Telegram
    # usen el mismo idioma que la interfaz.
    try:
        db = get_db()
        db.execute(
            "INSERT INTO settings (key, value) VALUES ('language', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (code,),
        )
        db.commit()
    except sqlite3.Error:
        pass
    return response


# ---------------------------------------------------------------------------
# Borradores
# ---------------------------------------------------------------------------


def _read_text() -> str:
    raw = request.form.get("text") or ""
    return raw.replace("\r\n", "\n").replace("\r", "\n").strip()


def _get_draft(item_id: int):
    row = get_db().execute(
        """
        SELECT i.*, s.name AS source_name, s.platform AS source_platform
          FROM items i JOIN sources s ON s.id = i.source_id
         WHERE i.id = ?
        """,
        (item_id,),
    ).fetchone()
    if row is None:
        abort(404)
    return row


def _draft_anchor(item_id: int) -> str:
    return url_for("main.dashboard") + f"#draft-{item_id}"


def _validate_for_x(text: str) -> str | None:
    if not text:
        return t("El texto no puede estar vacío.")
    if len(text) > MAX_STORED_TEXT:
        return t("El texto es demasiado largo (máximo {max} caracteres).", max=MAX_STORED_TEXT)
    length = posting.x_length(text)
    if length > posting.X_LIMIT:
        return t(
            "El texto ocupa {length} caracteres de X y el límite es {limit}. Acórtalo antes de continuar.",
            length=length,
            limit=posting.X_LIMIT,
        )
    return None


@bp.get("/")
@login_required
def dashboard():
    db = get_db()
    drafts = db.execute(
        """
        SELECT i.*, s.name AS source_name, s.platform AS source_platform
          FROM items i JOIN sources s ON s.id = i.source_id
         WHERE i.status IN ('pending', 'opened')
         ORDER BY CASE i.status WHEN 'pending' THEN 0 ELSE 1 END,
                  COALESCE(i.published_at, i.first_seen_at) DESC, i.id DESC
        """
    ).fetchall()
    return render_template("dashboard.html", drafts=drafts)


@bp.post("/drafts/<int:item_id>")
@login_required
def save_draft(item_id: int):
    item = _get_draft(item_id)
    text = _read_text()
    if item["status"] not in ("pending", "opened"):
        flash(t("Este borrador ya no está pendiente. Puedes recuperarlo desde Historial."), "error")
        return redirect(url_for("main.history"))
    if not text:
        flash(t("El texto no puede estar vacío."), "error")
    elif len(text) > MAX_STORED_TEXT:
        flash(
            t("El texto es demasiado largo (máximo {max} caracteres).", max=MAX_STORED_TEXT),
            "error",
        )
    else:
        db = get_db()
        db.execute("UPDATE items SET post_text = ? WHERE id = ?", (text, item_id))
        db.commit()
        flash(t("Borrador guardado."), "success")
    return redirect(_draft_anchor(item_id))


@bp.post("/drafts/<int:item_id>/open")
@login_required
def open_draft(item_id: int):
    item = _get_draft(item_id)
    if item["status"] not in ("pending", "opened"):
        flash(t("Este borrador ya no está pendiente. Puedes recuperarlo desde Historial."), "error")
        return redirect(url_for("main.history"))

    text = _read_text()
    error = _validate_for_x(text)
    if error:
        if text and len(text) <= MAX_STORED_TEXT:
            # Conservar lo que la persona había escrito para que no pierda los cambios.
            db = get_db()
            db.execute("UPDATE items SET post_text = ? WHERE id = ?", (text, item_id))
            db.commit()
        flash(error, "error")
        return redirect(_draft_anchor(item_id))

    db = get_db()
    db.execute(
        """
        UPDATE items
           SET post_text = ?, status = 'opened', opened_at = COALESCE(opened_at, ?)
         WHERE id = ?
        """,
        (text, now_iso(), item_id),
    )
    log_event(
        db,
        "INFO",
        t("Compositor de X abierto para: {title}", title=item["title"][:120]),
        source_id=item["source_id"],
        item_id=item_id,
    )
    db.commit()
    return redirect(posting.intent_url(text), code=303)


@bp.post("/drafts/<int:item_id>/published")
@login_required
def mark_published(item_id: int):
    item = _get_draft(item_id)
    if item["status"] not in ("pending", "opened"):
        flash(t("Este borrador ya no está pendiente."), "error")
        return redirect(_draft_anchor(item_id))

    text = _read_text()
    error = _validate_for_x(text)
    if error:
        if text and len(text) <= MAX_STORED_TEXT:
            db = get_db()
            db.execute("UPDATE items SET post_text = ? WHERE id = ?", (text, item_id))
            db.commit()
        flash(error, "error")
        return redirect(_draft_anchor(item_id))

    db = get_db()
    now = now_iso()
    db.execute(
        """
        UPDATE items
           SET post_text = ?, status = 'published', published_at_manual = ?,
               opened_at = COALESCE(opened_at, ?), discarded_at = NULL
         WHERE id = ?
        """,
        (text, now, now, item_id),
    )
    log_event(
        db,
        "INFO",
        t("Publicación confirmada manualmente: {title}", title=item["title"][:120]),
        source_id=item["source_id"],
        item_id=item_id,
    )
    db.commit()
    flash(t("Marcado como publicado. ¡Bien hecho!"), "success")
    return redirect(url_for("main.dashboard"))


@bp.post("/drafts/<int:item_id>/discard")
@login_required
def discard_draft(item_id: int):
    item = _get_draft(item_id)
    if item["status"] not in ("pending", "opened"):
        flash(t("Este borrador ya no está pendiente."), "error")
        return redirect(_draft_anchor(item_id))
    db = get_db()
    db.execute(
        "UPDATE items SET status = 'discarded', discarded_at = ? WHERE id = ?",
        (now_iso(), item_id),
    )
    log_event(
        db,
        "INFO",
        t("Borrador descartado: {title}", title=item["title"][:120]),
        source_id=item["source_id"],
        item_id=item_id,
    )
    db.commit()
    flash(t("Borrador descartado. Puedes recuperarlo desde Historial."), "info")
    return redirect(url_for("main.dashboard"))


@bp.post("/drafts/<int:item_id>/restore")
@login_required
def restore_draft(item_id: int):
    item = _get_draft(item_id)
    if item["status"] not in ("published", "discarded"):
        flash(t("Solo se pueden restaurar borradores publicados o descartados."), "error")
        return redirect(url_for("main.history"))
    db = get_db()
    db.execute(
        """
        UPDATE items
           SET status = 'pending', opened_at = NULL, published_at_manual = NULL,
               discarded_at = NULL
         WHERE id = ?
        """,
        (item_id,),
    )
    log_event(
        db,
        "INFO",
        t("Borrador restaurado: {title}", title=item["title"][:120]),
        source_id=item["source_id"],
        item_id=item_id,
    )
    db.commit()
    flash(t("Borrador restaurado en la cola de pendientes."), "success")
    return redirect(url_for("main.dashboard"))


@bp.get("/history")
@login_required
def history():
    db = get_db()
    items = db.execute(
        """
        SELECT i.*, s.name AS source_name, s.platform AS source_platform
          FROM items i JOIN sources s ON s.id = i.source_id
         WHERE i.status IN ('published', 'discarded')
         ORDER BY COALESCE(i.published_at_manual, i.discarded_at, i.first_seen_at) DESC, i.id DESC
         LIMIT 200
        """
    ).fetchall()
    logs = db.execute(
        """
        SELECT l.*, s.name AS source_name
          FROM logs l LEFT JOIN sources s ON s.id = l.source_id
         ORDER BY l.id DESC
         LIMIT 80
        """
    ).fetchall()
    return render_template("history.html", items=items, logs=logs)


# ---------------------------------------------------------------------------
# Fuentes
# ---------------------------------------------------------------------------


def _source_or_404(db, source_id: int):
    source = db.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
    if source is None:
        abort(404)
    return source


@bp.get("/sources")
@login_required
def sources_list():
    rows = get_db().execute(
        """
        SELECT s.*,
               (SELECT COUNT(*) FROM items i
                 WHERE i.source_id = s.id AND i.status IN ('pending', 'opened')) AS pending_count,
               (SELECT COUNT(*) FROM items i
                 WHERE i.source_id = s.id AND i.status = 'published') AS published_count
          FROM sources s
         ORDER BY s.id DESC
        """
    ).fetchall()
    return render_template("sources.html", sources=rows)


@bp.route("/sources/new", methods=["GET", "POST"])
@login_required
def source_new():
    if request.method == "GET":
        form = {
            "name": "",
            "platform": "rss",
            "feed_input": "",
            "template": "",
            "include_shorts": True,
        }
        return render_template(
            "source_form.html",
            mode="new",
            form=form,
            source=None,
            error=None,
            default_templates=posting.DEFAULT_TEMPLATES,
            placeholders=posting.PLACEHOLDERS_HELP,
        )

    form = {
        "name": (request.form.get("name") or "").strip(),
        "platform": (request.form.get("platform") or "rss").strip(),
        "feed_input": (request.form.get("feed_input") or "").strip(),
        "template": request.form.get("template") or "",
        "include_shorts": request.form.get("include_shorts") == "1",
    }
    error = None
    try:
        if not form["name"]:
            raise ValueError(t("Ponle un nombre a la fuente (por ejemplo: Blog o Canal de YouTube)."))
        if len(form["name"]) > 100:
            raise ValueError(t("El nombre es demasiado largo (máximo 100 caracteres)."))
        if form["platform"] not in ("rss", "youtube"):
            raise ValueError(t("Tipo de fuente no válido."))
        template = form["template"].strip() or posting.DEFAULT_TEMPLATES[form["platform"]]
        try:
            template = posting.validate_template(template)
        except posting.TemplateError as exc:
            raise ValueError(str(exc)) from exc

        if form["platform"] == "rss":
            feed_url = feeds.validate_feed_url(form["feed_input"])
        else:
            try:
                channel_id = feeds.resolve_youtube_input(form["feed_input"])
            except (ValueError, feeds.FeedError) as exc:
                raise ValueError(str(exc)) from exc
            feed_url = feeds.youtube_feed_url(channel_id, include_shorts=form["include_shorts"])

        db = get_db()
        if db.execute("SELECT id FROM sources WHERE feed_url = ?", (feed_url,)).fetchone():
            raise ValueError(t("Ya existe una fuente con ese feed."))
        now = now_iso()
        cursor = db.execute(
            """
            INSERT INTO sources (name, platform, feed_url, template, enabled, baseline_done,
                                 next_check_at, created_at)
            VALUES (?, ?, ?, ?, 1, 0, ?, ?)
            """,
            (form["name"], form["platform"], feed_url, template, now, now),
        )
        log_event(
            db,
            "INFO",
            t(
                "Fuente añadida: {name} ({platform}).",
                name=form["name"],
                platform=form["platform"],
            ),
            source_id=cursor.lastrowid,
        )
        db.commit()
        flash(
            t(
                "Fuente añadida. En su primera comprobación se registrarán las entradas actuales "
                "como línea base y no se creará ningún borrador de lo ya publicado."
            ),
            "success",
        )
        return redirect(url_for("main.sources_list"))
    except ValueError as exc:
        error = str(exc)
    except sqlite3.IntegrityError:
        error = t("Ya existe una fuente con ese feed.")
    if form["platform"] not in ("rss", "youtube"):
        form["platform"] = "rss"

    return render_template(
        "source_form.html",
        mode="new",
        form=form,
        source=None,
        error=error,
        default_templates=posting.DEFAULT_TEMPLATES,
        placeholders=posting.PLACEHOLDERS_HELP,
    )


@bp.route("/sources/<int:source_id>/edit", methods=["GET", "POST"])
@login_required
def source_edit(source_id: int):
    db = get_db()
    source = _source_or_404(db, source_id)
    form = {
        "name": source["name"],
        "platform": source["platform"],
        "feed_input": "",
        "template": source["template"],
        "include_shorts": True,
    }
    if request.method == "POST":
        form["name"] = (request.form.get("name") or "").strip()
        form["template"] = request.form.get("template") or ""
        error = None
        try:
            if not form["name"]:
                raise ValueError(t("El nombre no puede estar vacío."))
            if len(form["name"]) > 100:
                raise ValueError(t("El nombre es demasiado largo (máximo 100 caracteres)."))
            raw_template = form["template"].strip() or posting.DEFAULT_TEMPLATES[source["platform"]]
            try:
                template = posting.validate_template(raw_template)
            except posting.TemplateError as exc:
                raise ValueError(str(exc)) from exc
            db.execute(
                "UPDATE sources SET name = ?, template = ? WHERE id = ?",
                (form["name"], template, source_id),
            )
            log_event(
                db,
                "INFO",
                t("Fuente actualizada: {name}.", name=form["name"]),
                source_id=source_id,
            )
            db.commit()
            flash(
                t(
                    "Fuente actualizada. La nueva plantilla se aplicará a los borradores que se creen "
                    "a partir de ahora."
                ),
                "success",
            )
            return redirect(url_for("main.sources_list"))
        except ValueError as exc:
            error = str(exc)
        return render_template(
            "source_form.html",
            mode="edit",
            form=form,
            source=source,
            error=error,
            default_templates=posting.DEFAULT_TEMPLATES,
            placeholders=posting.PLACEHOLDERS_HELP,
        )
    return render_template(
        "source_form.html",
        mode="edit",
        form=form,
        source=source,
        error=None,
        default_templates=posting.DEFAULT_TEMPLATES,
        placeholders=posting.PLACEHOLDERS_HELP,
    )


@bp.post("/sources/<int:source_id>/check")
@login_required
def source_check(source_id: int):
    db = get_db()
    source = _source_or_404(db, source_id)
    if not source["enabled"]:
        flash(t("La fuente está pausada; actívala para poder comprobarla."), "error")
    else:
        db.execute("UPDATE sources SET next_check_at = ? WHERE id = ?", (now_iso(), source_id))
        db.commit()
        flash(
            t(
                "Comprobación programada. Se hará en unos segundos; recarga la página para ver el resultado."
            ),
            "info",
        )
    return redirect(url_for("main.sources_list"))


@bp.post("/sources/<int:source_id>/test")
@login_required
def source_test(source_id: int):
    db = get_db()
    _source_or_404(db, source_id)
    item_id, message, ok = worker.create_test_draft(source_id)
    flash(message, "success" if ok else "error")
    if ok and item_id:
        return redirect(_draft_anchor(item_id))
    return redirect(url_for("main.sources_list"))


@bp.post("/sources/<int:source_id>/toggle")
@login_required
def source_toggle(source_id: int):
    db = get_db()
    source = _source_or_404(db, source_id)
    if source["enabled"]:
        db.execute("UPDATE sources SET enabled = 0 WHERE id = ?", (source_id,))
        log_event(
            db,
            "INFO",
            t("Fuente pausada: {name}.", name=source["name"]),
            source_id=source_id,
        )
        message = t("Fuente pausada.")
    else:
        db.execute(
            "UPDATE sources SET enabled = 1, next_check_at = ? WHERE id = ?",
            (now_iso(), source_id),
        )
        log_event(
            db,
            "INFO",
            t("Fuente reactivada: {name}.", name=source["name"]),
            source_id=source_id,
        )
        message = t("Fuente reactivada; se comprobará en unos segundos.")
    db.commit()
    flash(message, "info")
    return redirect(url_for("main.sources_list"))


@bp.post("/sources/<int:source_id>/delete")
@login_required
def source_delete(source_id: int):
    db = get_db()
    source = _source_or_404(db, source_id)
    name = source["name"]
    db.execute("DELETE FROM sources WHERE id = ?", (source_id,))
    log_event(db, "INFO", t("Fuente eliminada: {name}.", name=name))
    db.commit()
    flash(t("Fuente eliminada junto con sus borradores e historial."), "info")
    return redirect(url_for("main.sources_list"))


@bp.get("/healthz")
def healthz():
    get_db().execute("SELECT 1").fetchone()
    return {"status": "ok"}
