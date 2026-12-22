from __future__ import annotations

import os
import threading

import pytest

from publicarx import create_app, posting
from publicarx.config import build_config
from publicarx.db import connect
from publicarx.timeutil import localtime, parse_iso, resolve_timezone, to_iso
from tests.support import extract_csrf, fetch_logs, insert_item, insert_source, login, PASSWORD


@pytest.fixture
def clean_env(monkeypatch):
    for name in (
        "PUBLICARX_PASSWORD",
        "PUBLICARX_SECRET_KEY",
        "PUBLICARX_BASE_URL",
        "PUBLICARX_TIMEZONE",
        "PUBLICARX_SECURE_COOKIES",
        "PUBLICARX_DATA_DIR",
        "PUBLICARX_FEED_TIMEOUT",
        "PUBLICARX_MAX_FEED_BYTES",
        "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_CHAT_ID",
    ):
        monkeypatch.delenv(name, raising=False)


def test_config_generates_password_and_secret_once(tmp_path, clean_env):
    data_dir = tmp_path / "data"
    cfg = build_config({"DATA_DIR": str(data_dir)})
    assert cfg["GENERATED_PASSWORD"] is True
    assert cfg["DATA_DIR"] == data_dir.resolve()
    assert cfg["DB_PATH"] == data_dir.resolve() / "publicarx.db"
    assert len(cfg["PASSWORD"]) >= 12

    password_file = data_dir / "initial_password.txt"
    assert password_file.read_text(encoding="utf-8").strip() == cfg["PASSWORD"]
    secret_file = data_dir / ".secret_key"
    assert secret_file.read_text(encoding="utf-8").strip() == cfg["SECRET_KEY"]
    assert len(cfg["SECRET_KEY"]) == 64
    assert cfg["BASE_URL"] == ""
    assert cfg["TIMEZONE"] == "UTC"
    assert cfg["SESSION_COOKIE_SECURE"] is False
    assert cfg["TELEGRAM_BOT_TOKEN"] == ""
    assert cfg["TELEGRAM_CHAT_ID"] == ""
    assert cfg["FEED_TIMEOUT"] == 20.0
    assert cfg["MAX_FEED_BYTES"] == 2 * 1024 * 1024

    # En el siguiente arranque se reutilizan contraseña y clave.
    again = build_config({"DATA_DIR": str(data_dir)})
    assert again["GENERATED_PASSWORD"] is False
    assert again["PASSWORD"] == cfg["PASSWORD"]
    assert again["SECRET_KEY"] == cfg["SECRET_KEY"]

    if os.name == "posix":
        assert (password_file.stat().st_mode & 0o777) == 0o600
        assert (secret_file.stat().st_mode & 0o777) == 0o600


def test_config_reads_environment_and_overrides(tmp_path, clean_env, monkeypatch):
    monkeypatch.setenv("PUBLICARX_DATA_DIR", str(tmp_path / "envdir"))
    monkeypatch.setenv("PUBLICARX_PASSWORD", "desde-env")
    monkeypatch.setenv("PUBLICARX_SECRET_KEY", "clave-env")
    monkeypatch.setenv("PUBLICARX_BASE_URL", "https://x.example.com/")
    monkeypatch.setenv("PUBLICARX_TIMEZONE", "Europe/Madrid")
    monkeypatch.setenv("PUBLICARX_SECURE_COOKIES", "1")
    monkeypatch.setenv("PUBLICARX_FEED_TIMEOUT", "7.5")
    monkeypatch.setenv("PUBLICARX_MAX_FEED_BYTES", "1000")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "tok")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")

    cfg = build_config()
    assert cfg["DATA_DIR"] == (tmp_path / "envdir").resolve()
    assert cfg["PASSWORD"] == "desde-env"
    assert cfg["GENERATED_PASSWORD"] is False
    assert cfg["SECRET_KEY"] == "clave-env"
    assert cfg["BASE_URL"] == "https://x.example.com"
    assert cfg["TIMEZONE"] == "Europe/Madrid"
    assert cfg["SESSION_COOKIE_SECURE"] is True
    assert cfg["FEED_TIMEOUT"] == 7.5
    assert cfg["MAX_FEED_BYTES"] == 1000
    assert cfg["TELEGRAM_BOT_TOKEN"] == "tok"
    assert cfg["TELEGRAM_CHAT_ID"] == "42"
    assert not (tmp_path / "envdir" / "initial_password.txt").exists()

    overridden = build_config(
        {
            "DATA_DIR": str(tmp_path / "otro"),
            "PASSWORD": "override",
            "TIMEZONE": "America/Bogota",
            "SESSION_COOKIE_SECURE": False,
            "BASE_URL": "",
        }
    )
    assert overridden["PASSWORD"] == "override"
    assert overridden["GENERATED_PASSWORD"] is False
    assert overridden["TIMEZONE"] == "America/Bogota"
    assert overridden["SESSION_COOKIE_SECURE"] is False
    assert overridden["BASE_URL"] == ""
    # La clave de firma sigue viniendo del entorno si no se pasa override.
    assert overridden["SECRET_KEY"] == "clave-env"


def test_truthy_values_for_secure_cookies(clean_env, tmp_path, monkeypatch):
    for value, expected in (("1", True), ("true", True), ("yes", True), ("on", True), ("sí", True), ("0", False), ("no", False), ("", False)):
        monkeypatch.setenv("PUBLICARX_SECURE_COOKIES", value)
        cfg = build_config({"DATA_DIR": str(tmp_path / f"d{value or 'vacio'}"), "PASSWORD": "x", "SECRET_KEY": "y"})
        assert cfg["SESSION_COOKIE_SECURE"] is expected, value


def test_blank_password_env_falls_back_to_generated_file(tmp_path, clean_env, monkeypatch):
    monkeypatch.setenv("PUBLICARX_PASSWORD", "   ")
    cfg = build_config({"DATA_DIR": str(tmp_path / "data")})
    assert cfg["GENERATED_PASSWORD"] is True
    assert cfg["PASSWORD"].strip() == cfg["PASSWORD"]
    assert (tmp_path / "data" / "initial_password.txt").exists()


def test_create_app_generated_password_allows_login(tmp_path, clean_env):
    app = create_app({"DATA_DIR": str(tmp_path / "data"), "TESTING": True, "SECRET_KEY": "s"})
    password = app.config["PASSWORD"]
    assert app.config["GENERATED_PASSWORD"] is True
    assert password == (tmp_path / "data" / "initial_password.txt").read_text(encoding="utf-8").strip()

    client = app.test_client()
    assert login(client, password=password).status_code == 302
    assert client.get("/").status_code == 200


def test_create_app_does_not_start_worker(tmp_path, clean_env):
    app = create_app({"DATA_DIR": str(tmp_path / "data"), "PASSWORD": "p", "SECRET_KEY": "s"})
    names = [t.name for t in threading.enumerate()]
    assert "publicarx-worker" not in names


def test_session_cookie_flags_secure_optional(tmp_path, clean_env):
    app = create_app({"DATA_DIR": str(tmp_path / "data"), "PASSWORD": PASSWORD, "SECRET_KEY": "s", "SESSION_COOKIE_SECURE": False})
    client = app.test_client()
    page = client.get("/login")
    response = client.post("/login", data={"password": PASSWORD, "csrf_token": extract_csrf(page)})
    cookie = response.headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie and "Secure" not in cookie

    secure_app = create_app(
        {"DATA_DIR": str(tmp_path / "data2"), "PASSWORD": PASSWORD, "SECRET_KEY": "s", "SESSION_COOKIE_SECURE": True}
    )
    secure_client = secure_app.test_client()
    page = secure_client.get("/login")
    response = secure_client.post(
        "/login", data={"password": PASSWORD, "csrf_token": extract_csrf(page)}, environ_base={"wsgi.url_scheme": "https"}
    )
    assert "Secure" in response.headers["Set-Cookie"]


def test_defaults_and_custom_timezone(tmp_path, clean_env, app):
    def make(**extra):
        opts = {"DATA_DIR": str(tmp_path / f"app-{len(extra)}-{abs(hash(str(extra)))}"), "PASSWORD": PASSWORD, "SECRET_KEY": "s", "TESTING": True}
        opts.update(extra)
        return create_app(opts)

    madrid = make(TIMEZONE="Europe/Madrid")
    assert madrid.config["TIMEZONE"] == "Europe/Madrid"
    client = madrid.test_client()
    login(client)
    with madrid.app_context():
        source_id = insert_source(madrid, last_checked_at="2026-12-21T23:30:00Z")
        insert_item(
            madrid, source_id, status="pending", post_text="Hola\n\nhttps://example.com/post-1",
            published_at="2026-12-21T23:30:00Z", first_seen_at="2026-12-21T23:30:00Z",
        )
    html = client.get("/").get_data(as_text=True)
    # 23:30 UTC del 21 en Madrid (UTC+1 en diciembre) son las 00:30 del día 22.
    assert "22/12/2026 00:30" in html

    invalid = make(TIMEZONE="Marte/Olimpo")
    assert invalid.config["TIMEZONE"] == "UTC"


def test_timeutil_helpers():
    assert to_iso(parse_iso("2026-12-21T10:00:00Z")) == "2026-12-21T10:00:00Z"
    assert parse_iso("2026-12-21T11:00:00+01:00").hour == 10
    assert parse_iso("no-es-fecha") is None
    assert parse_iso(None) is None
    assert localtime(None) == "—"
    assert localtime("basura") == "—"
    assert localtime("2026-12-21T10:00:00Z", "Europe/Madrid") == "21/12/2026 11:00"
    assert localtime("2026-12-21T10:00:00Z", "Asia/Tokyo") == "21/12/2026 19:00"
    assert localtime("2026-12-21T10:00:00Z", "Europe/Madrid", "%H:%M") == "11:00"
    assert localtime("2026-12-21T10:00:00Z", "Zona/Mala") == "21/12/2026 10:00"
    tz, name = resolve_timezone("America/Bogota")
    assert name == "America/Bogota" and tz.key == "America/Bogota"
    tz, name = resolve_timezone("Nope/Nope")
    assert name == "UTC" and tz.key == "UTC"


def test_database_uses_wal_and_foreign_keys(app):
    db = connect(app.config["DB_PATH"])
    try:
        assert db.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert {"sources", "items", "logs", "settings"} <= tables
    finally:
        db.close()


def test_oversized_request_returns_spanish_413(app, client):
    big = "password=" + "x" * (300 * 1024)
    response = client.post(
        "/login", data=big, content_type="application/x-www-form-urlencoded"
    )
    assert response.status_code == 413
    assert "Solicitud demasiado grande" in response.get_data(as_text=True)


def test_login_page_is_not_cached_and_has_security_headers(client):
    response = client.get("/login")
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]


def test_template_injection_in_names_is_escaped(app, auth_client):
    insert_source(app, name='<script>alert("xss")</script>', feed_url="https://example.com/feed-xss")
    html = auth_client.get("/sources").get_data(as_text=True)
    assert "<script>alert(\"xss\")</script>" not in html
    assert "&lt;script&gt;alert(&#34;xss&#34;)&lt;/script&gt;" in html or "&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;" in html


def test_new_source_with_script_and_quotes_is_escaped_in_confirm_attr(app, auth_client):
    insert_source(app, name="Blog 'con\" comillas", feed_url="https://example.com/feed-quotes")
    html = auth_client.get("/sources").get_data(as_text=True)
    assert "Blog 'con&#34; comillas" in html or "Blog &#39;con&#34; comillas" in html
    assert "data-confirm=\"¿Eliminar «Blog" in html
