"""Fábrica de la aplicación Sparrow."""
from __future__ import annotations

import threading
from datetime import timedelta
from pathlib import Path

from flask import Flask, render_template, request, session, url_for
from werkzeug.exceptions import HTTPException

from . import posting
from .config import build_config
from .db import close_db, get_db, init_db
from .i18n import get_locale, t
from .routes import bp, csrf_token
from .timeutil import localtime, resolve_timezone

ERROR_TEXTS = {
    400: (
        "Solicitud incorrecta",
        "La petición no es válida. Vuelve atrás e inténtalo de nuevo.",
    ),
    403: ("Acceso denegado", "No tienes permiso para ver esta página."),
    404: ("Página no encontrada", "La dirección que buscas no existe o ha cambiado."),
    405: ("Método no permitido", "Esta acción no se puede hacer desde esa dirección."),
    413: ("Solicitud demasiado grande", "El contenido enviado es demasiado grande."),
    429: ("Demasiadas peticiones", "Espera un momento antes de volver a intentarlo."),
    500: (
        "Error interno",
        "Algo ha fallado en el servidor. Inténtalo de nuevo en unos minutos.",
    ),
}


def create_app(overrides: dict | None = None) -> Flask:
    overrides = dict(overrides or {})
    cfg = build_config(overrides)

    app = Flask(__name__)
    app.config.update(cfg)
    _tz, tz_name = resolve_timezone(cfg["TIMEZONE"])
    app.config.update(
        TIMEZONE=tz_name,
        SECRET_KEY=cfg["SECRET_KEY"],
        TESTING=bool(overrides.get("TESTING", False)),
        SESSION_COOKIE_NAME="publicarx_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=bool(cfg["SESSION_COOKIE_SECURE"]),
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        MAX_CONTENT_LENGTH=256 * 1024,
    )

    init_db(cfg["DB_PATH"])
    app.teardown_appcontext(close_db)

    app.jinja_env.filters["localtime"] = (
        lambda value, fmt="%d/%m/%Y %H:%M": localtime(value, tz_name, fmt)
    )
    app.jinja_env.filters["x_len"] = posting.x_length
    app.jinja_env.globals["csrf_token"] = csrf_token
    app.jinja_env.globals["x_limit"] = posting.X_LIMIT
    app.jinja_env.globals["placeholders_help"] = posting.PLACEHOLDERS_HELP
    app.jinja_env.globals["t"] = t

    @app.context_processor
    def inject_layout_globals():
        pending = 0
        if session.get("authenticated"):
            try:
                row = get_db().execute(
                    "SELECT COUNT(*) FROM items WHERE status IN ('pending', 'opened')"
                ).fetchone()
                pending = int(row[0]) if row else 0
            except Exception:  # pragma: no cover - la barra no debe romper la página
                pending = 0
        current_lang = get_locale()
        next_path = request.full_path if request.query_string else request.path
        lang_urls = {
            code: url_for("main.set_language", lang=code, next=next_path)
            for code in ("es", "en")
        }
        return {
            "pending_nav_count": pending,
            "app_name": "Sparrow",
            "current_lang": current_lang,
            "lang_urls": lang_urls,
        }

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' https: data:; style-src 'self'; "
            "script-src 'self'; connect-src 'self'; font-src 'self'; frame-ancestors 'none'; "
            "base-uri 'self'; form-action 'self' https://x.com https://*.x.com "
            "https://twitter.com https://*.twitter.com",
        )
        if request.endpoint != "static":
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.errorhandler(HTTPException)
    def handle_http_error(error):
        code = error.code or 500
        default_name, default_desc = ERROR_TEXTS.get(
            code, (error.name, error.description)
        )
        description = error.description
        if (
            not description
            or code == 404
            or description == getattr(type(error), "description", None)
        ):
            description = default_desc
        return (
            render_template(
                "error.html",
                code=code,
                name=t(default_name),
                description=t(description),
            ),
            code,
        )

    app.extensions["login_failures"] = {}
    app.extensions["login_lock"] = threading.Lock()
    app.register_blueprint(bp)

    if app.config.get("GENERATED_PASSWORD"):
        app.logger.warning(
            "No se definió PUBLICARX_PASSWORD; se usa la contraseña inicial generada en %s",
            Path(cfg["DATA_DIR"]) / "initial_password.txt",
        )

    return app
