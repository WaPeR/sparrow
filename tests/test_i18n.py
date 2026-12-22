from __future__ import annotations

from publicarx import worker
from publicarx.db import connect
from publicarx.i18n import parse_accept_language, t

from tests.support import extract_csrf, get_csrf, insert_item, insert_source

SLOGAN_ES = "Sparrow te avisa. Tú solo tienes que publicar."
SLOGAN_EN = "Sparrow gives you a heads-up. All you have to do is publish."


def test_default_language_is_spanish_and_brand_is_sparrow(client):
    response = client.get("/login")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert '<html lang="es"' in html
    assert "Sparrow" in html
    assert SLOGAN_ES in html
    assert "Entrar" in html
    assert "Publicar X" not in html
    assert 'data-copied="Copiado"' in html
    assert 'data-theme-label-dark="Activar tema oscuro"' in html
    assert 'href="/static/favicon-32.png"' in html
    assert 'src="/static/icon-192.png"' in html
    assert '<img class="brand-mark"' in html


def test_icon_assets_are_served(client):
    for path in ("/static/favicon-32.png", "/static/icon-192.png", "/static/apple-touch-icon.png"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.mimetype == "image/png"
        assert len(response.get_data()) > 100


def test_accept_language_selects_english(client):
    response = client.get("/login", headers={"Accept-Language": "en-US,en;q=0.9,es;q=0.5"})
    html = response.get_data(as_text=True)
    assert '<html lang="en"' in html
    assert "Sign in" in html
    assert SLOGAN_EN in html
    assert "Entrar" not in html
    assert 'data-copied="Copied"' in html
    assert 'data-over-limit="Shorten the text: it exceeds the X limit."' in html
    assert 'data-theme-label-dark="Switch to dark theme"' in html


def test_accept_language_parser_handles_quality_and_unknowns():
    assert parse_accept_language("es-ES,es;q=0.9,en;q=0.8") == "es"
    assert parse_accept_language("fr-FR,en-GB;q=0.7,es;q=0.5") == "en"
    assert parse_accept_language("de-DE,fr;q=0.8") is None
    assert parse_accept_language("en;q=0,es;q=0.5") == "es"
    assert parse_accept_language(None) is None


def test_language_selector_sets_cookie_and_saved_language(auth_client, app):
    response = auth_client.get("/language/en?next=/sources")
    assert response.status_code == 302
    assert response.headers["Location"] == "/sources"
    cookie = response.headers["Set-Cookie"]
    assert "sparrow_lang=en" in cookie
    assert "HttpOnly" in cookie

    page = auth_client.get("/sources")
    html = page.get_data(as_text=True)
    assert '<html lang="en"' in html
    assert "Sources" in html
    assert "Add source" in html
    assert "Fuentes" not in html

    # La cookie manual tiene prioridad sobre el idioma del navegador.
    page = auth_client.get("/sources", headers={"Accept-Language": "es-ES,es;q=0.9"})
    assert '<html lang="en"' in page.get_data(as_text=True)

    # El idioma elegido también se guarda para el worker y Telegram.
    db = connect(app.config["DB_PATH"])
    try:
        row = db.execute("SELECT value FROM settings WHERE key = 'language'").fetchone()
    finally:
        db.close()
    assert row is not None and row["value"] == "en"

    with app.app_context():
        assert t("Borrador guardado.") == "Draft saved."
        assert worker.create_test_draft(999)[1] == "The source does not exist."

    response = auth_client.get("/language/es?next=/sources")
    assert response.status_code == 302
    page = auth_client.get("/sources")
    page_html = page.get_data(as_text=True)
    assert '<html lang="es"' in page_html
    assert "Añadir fuente" in page_html
    assert "Add source" not in page_html


def test_invalid_language_and_unsafe_next(client):
    assert client.get("/language/fr").status_code == 404
    response = client.get("/language/en?next=https://evil.example/robo")
    assert response.status_code == 302
    assert response.headers["Location"] == "/"
    response = client.get("/language/en?next=//evil.example")
    assert response.status_code == 302
    assert response.headers["Location"] == "/"


def test_english_ui_and_backend_messages(auth_client, app):
    page = auth_client.get("/sources/new", headers={"Accept-Language": "en-US,en;q=0.9"})
    html = page.get_data(as_text=True)
    assert "Add source" in html
    assert "Source type" in html
    assert "Feed RSS o Atom" not in html

    source_id = insert_source(app, baseline_done=1)
    item_id = insert_item(app, source_id, status="pending")

    page = auth_client.get("/", headers={"Accept-Language": "en-US,en;q=0.9"})
    html = page.get_data(as_text=True)
    assert "Drafts" in html
    assert "I already posted it" in html
    assert "Discard" in html
    assert "Pending" in html
    assert "No hay borradores pendientes" not in html

    # Guardar texto válido muestra el aviso en inglés.
    csrf = get_csrf(auth_client, "/")
    response = auth_client.post(
        f"/drafts/{item_id}",
        data={"csrf_token": csrf, "text": "Hello\n\nhttps://example.com/post-1"},
        headers={"Accept-Language": "en-US,en;q=0.9"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "Draft saved." in response.get_data(as_text=True)

    # Validación de fuente en inglés.
    page = auth_client.get("/sources/new", headers={"Accept-Language": "en-US,en;q=0.9"})
    csrf = extract_csrf(page)
    response = auth_client.post(
        "/sources/new",
        data={"csrf_token": csrf, "name": "", "platform": "rss", "feed_input": ""},
        headers={"Accept-Language": "en-US,en;q=0.9"},
    )
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Give the source a name" in html

    # Error de login en inglés.
    client2 = app.test_client()
    page = client2.get("/login", headers={"Accept-Language": "en"})
    csrf = extract_csrf(page)
    response = client2.post(
        "/login",
        data={"password": "bad", "csrf_token": csrf},
        headers={"Accept-Language": "en"},
    )
    assert response.status_code == 401
    assert "Incorrect password." in response.get_data(as_text=True)
