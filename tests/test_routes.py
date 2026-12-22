from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import pytest

from publicarx import feeds, posting, worker
from publicarx.db import connect
from publicarx.timeutil import now_iso
from tests.support import (
    CHANNEL_ID,
    PASSWORD,
    extract_csrf,
    fetch_items,
    fetch_logs,
    fetch_source,
    get_csrf,
    insert_item,
    insert_source,
    login,
    rss_bytes,
    rss_item,
)


def _count(app, table, where="", params=()):
    db = connect(app.config["DB_PATH"])
    try:
        sql = f"SELECT COUNT(*) FROM {table}"
        if where:
            sql += " WHERE " + where
        return db.execute(sql, params).fetchone()[0]
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Autenticación, CSRF y cabeceras
# ---------------------------------------------------------------------------


def test_unauthenticated_requests_redirect_to_login_with_next(client):
    for path in ("/", "/sources", "/history", "/sources/new"):
        response = client.get(path)
        assert response.status_code == 302, path
        parts = urlsplit(response.headers["Location"])
        assert parts.path == "/login"
        assert parse_qs(parts.query)["next"] == [path]

    response = client.get("/history?pagina=2")
    next_value = parse_qs(urlsplit(response.headers["Location"]).query)["next"][0]
    assert next_value == "/history?pagina=2"

    # Los POST tampoco se pueden usar sin sesión (el CSRF se comprueba antes).
    for path in ("/drafts/1", "/drafts/1/open", "/drafts/1/published", "/sources/1/delete", "/logout"):
        assert client.post(path).status_code == 400
        assert client.post(path, data={"csrf_token": "inventado"}).status_code == 400


def test_healthz_is_public_and_security_headers_are_set(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    csp = response.headers["Content-Security-Policy"]
    assert "default-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "script-src 'self'" in csp
    assert "form-action 'self' https://x.com" in csp
    assert response.headers["Cache-Control"] == "no-store"


def test_login_page_and_authenticated_redirect(client):
    response = client.get("/login")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'name="password"' in html
    assert 'name="csrf_token"' in html
    assert "Entrar" in html

    assert login(client).status_code == 302
    again = client.get("/login")
    assert again.status_code == 302
    assert again.headers["Location"] == "/"


def test_login_wrong_password_and_rate_limit(client):
    token = get_csrf(client, "/login")
    for _ in range(10):
        response = client.post("/login", data={"password": "mala", "csrf_token": token})
        assert response.status_code == 401
        assert "Contraseña incorrecta." in response.get_data(as_text=True)

    blocked = client.post("/login", data={"password": PASSWORD, "csrf_token": token})
    assert blocked.status_code == 429
    assert "Demasiados intentos fallidos" in blocked.get_data(as_text=True)
    # Sigue sin haber sesión.
    assert client.get("/").status_code == 302


def test_login_ignores_external_next_and_accepts_local_next(client):
    response = login(client, next_url="https://evil.example/robo")
    assert response.status_code == 302
    assert response.headers["Location"] == "/"


@pytest.mark.parametrize("target", ["//evil.example", "/\\evil.example", "javascript:alert(1)"])
def test_login_blocks_open_redirect_variants(app, client, target):
    response = login(client, next_url=target)
    assert response.status_code == 302
    assert response.headers["Location"] == "/"


def test_login_redirects_to_local_next(client):
    response = login(client, next_url="/history")
    assert response.status_code == 302
    assert response.headers["Location"] == "/history"
    assert client.get("/history").status_code == 200


def test_login_rate_limit_is_per_ip(app, client):
    token = get_csrf(client, "/login")
    for _ in range(10):
        client.post("/login", data={"password": "mala", "csrf_token": token}, environ_base={"REMOTE_ADDR": "10.0.0.1"})
    # Otra IP no está bloqueada.
    response = client.post(
        "/login",
        data={"password": PASSWORD, "csrf_token": token},
        environ_base={"REMOTE_ADDR": "10.0.0.2"},
    )
    assert response.status_code == 302


def test_logout_requires_csrf_and_clears_session(auth_client):
    assert auth_client.post("/logout", data={}).status_code == 400
    token = get_csrf(auth_client, "/")
    response = auth_client.post("/logout", data={"csrf_token": token})
    assert response.status_code == 302
    assert response.headers["Location"] == "/login"
    assert auth_client.get("/").status_code == 302


def test_post_without_csrf_or_with_wrong_token_is_rejected(app, auth_client):
    source_id = insert_source(app)
    draft_id = insert_item(app, source_id)
    token = get_csrf(auth_client, "/")

    for path in (f"/drafts/{draft_id}", f"/drafts/{draft_id}/open", f"/drafts/{draft_id}/published",
                 f"/drafts/{draft_id}/discard", f"/sources/{source_id}/check", f"/sources/{source_id}/toggle",
                 f"/sources/{source_id}/delete", "/sources/new", f"/sources/{source_id}/edit"):
        missing = auth_client.post(path, data={"text": "x", "name": "x"})
        assert missing.status_code == 400, path
        wrong = auth_client.post(path, data={"text": "x", "name": "x", "csrf_token": token + "x"})
        assert wrong.status_code == 400, path

    # Nada cambió.
    assert fetch_items(app)[0]["status"] == "pending"
    assert fetch_items(app)[0]["post_text"] == "Texto de prueba\n\nhttps://example.com/post-1"
    assert fetch_source(app, source_id)["enabled"] == 1
    body = auth_client.post(f"/drafts/{draft_id}", data={"text": "x"}).get_data(as_text=True)
    assert "Token de seguridad inválido o caducado" in body
    assert "Solicitud incorrecta" in body  # página de error en español


def test_csrf_token_from_another_session_is_rejected(app, auth_client):
    other = app.test_client()
    other_token = get_csrf(other, "/login")
    source_id = insert_source(app)
    draft_id = insert_item(app, source_id)
    response = auth_client.post(f"/drafts/{draft_id}", data={"text": "x", "csrf_token": other_token})
    assert response.status_code == 400


# ---------------------------------------------------------------------------
# Panel de borradores
# ---------------------------------------------------------------------------


def test_empty_dashboard(app, auth_client):
    response = auth_client.get("/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "No hay borradores pendientes" in html
    assert "Añadir una fuente" in html
    assert "/static/theme.js" in html
    assert 'data-theme-toggle' in html


def test_dashboard_shows_only_active_drafts_with_metadata(app, auth_client):
    rss_id = insert_source(app, name="Mi blog", platform="rss", feed_url="https://blog.example/feed")
    yt_id = insert_source(app, name="Mi canal", platform="youtube", feed_url="https://www.youtube.com/feeds/videos.xml?channel_id=" + CHANNEL_ID)
    pending = insert_item(
        app, rss_id, guid="g-pending", title="Entrada pendiente", link="https://blog.example/p1",
        status="pending", post_text="Hola\n\nhttps://blog.example/p1",
        published_at="2026-12-20T10:00:00Z", image_url="https://blog.example/img.jpg",
    )
    opened = insert_item(
        app, yt_id, guid="g-opened", title="Vídeo abierto", link="https://youtube.com/watch?v=x",
        status="opened", post_text="🎬 Vídeo abierto\n\nhttps://youtube.com/watch?v=x",
        opened_at="2026-12-21T10:00:00Z",
    )
    for status in ("published", "discarded", "ignored"):
        insert_item(app, rss_id, guid=f"g-{status}", title=f"Título {status}", status=status)

    response = auth_client.get("/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)

    assert "Entrada pendiente" in html
    assert "Vídeo abierto" in html
    for status in ("published", "discarded", "ignored"):
        assert f"Título {status}" not in html

    assert "Mi blog" in html and "Mi canal" in html
    assert "Pendiente" in html and "Abierto en X · confirma" in html
    assert f'id="draft-{pending}"' in html and f'id="draft-{opened}"' in html
    assert "https://blog.example/img.jpg" in html
    assert "Hola\n\nhttps://blog.example/p1" in html
    # x_length: 4 + 2 (newlines) + 23 (URL) = 29
    assert "29/280" in html
    assert "🎬 Vídeo abierto" in html  # 2 (emoji) + 1 + 13 + 2 + 23 = 41
    assert "41/280" in html
    # Botonera completa. «Ya lo publiqué» también está en los pendientes
    # (por ejemplo si se publicó desde el botón del aviso de Telegram).
    assert f'formaction="/drafts/{pending}/open"' in html
    assert f'formaction="/drafts/{pending}"' in html
    assert f'formaction="/drafts/{pending}/published"' in html
    assert f'formaction="/drafts/{pending}/discard"' in html
    assert f'formaction="/drafts/{opened}/published"' in html
    assert f'formaction="/drafts/{opened}/open"' in html
    # Las acciones que cambian estado nunca son enlaces GET.
    assert f'href="/drafts/{pending}/open"' not in html
    assert f'href="/drafts/{pending}/published"' not in html
    assert "Ver en X" not in html
    # Contador del nav: 2 borradores activos.
    assert 'class="nav-count">2</span>' in html


def test_dashboard_marks_over_limit_drafts(app, auth_client):
    source_id = insert_source(app)
    insert_item(app, source_id, guid="g-long", title="Muy largo", post_text="a" * 281)
    html = auth_client.get("/").get_data(as_text=True)
    assert "281/280" in html
    assert "over" in html
    assert "Publicar en X" in html


def test_save_draft_normalizes_text_and_redirects_to_anchor(app, auth_client):
    source_id = insert_source(app)
    draft_id = insert_item(app, source_id)
    token = get_csrf(auth_client, "/")

    response = auth_client.post(
        f"/drafts/{draft_id}",
        data={"text": "  Nuevo texto\r\n\r\nhttps://example.com/post-1  ", "csrf_token": token},
    )
    assert response.status_code == 302
    assert response.headers["Location"] == f"/#draft-{draft_id}"

    draft = fetch_items(app)[0]
    assert draft["post_text"] == "Nuevo texto\n\nhttps://example.com/post-1"
    assert draft["status"] == "pending"

    page = auth_client.get("/")
    assert page.status_code == 200
    assert "Borrador guardado." in page.get_data(as_text=True)


def test_save_draft_rejects_empty_and_huge_text(app, auth_client):
    source_id = insert_source(app)
    draft_id = insert_item(app, source_id, post_text="Original")
    token = get_csrf(auth_client, "/")

    response = auth_client.post(f"/drafts/{draft_id}", data={"text": "   ", "csrf_token": token})
    assert response.status_code == 302
    page = auth_client.get(response.headers["Location"]).get_data(as_text=True)
    assert "El texto no puede estar vacío." in page
    assert fetch_items(app)[0]["post_text"] == "Original"

    huge = "x" * 2001
    response = auth_client.post(f"/drafts/{draft_id}", data={"text": huge, "csrf_token": token})
    page = auth_client.get(response.headers["Location"]).get_data(as_text=True)
    assert "demasiado largo" in page
    assert fetch_items(app)[0]["post_text"] == "Original"


def test_save_draft_allows_over_280_so_user_can_keep_editing(app, auth_client):
    source_id = insert_source(app)
    draft_id = insert_item(app, source_id)
    token = get_csrf(auth_client, "/")
    over = "x" * 300
    response = auth_client.post(f"/drafts/{draft_id}", data={"text": over, "csrf_token": token})
    assert response.status_code == 302
    assert fetch_items(app)[0]["post_text"] == over


def test_save_draft_on_non_pending_item_redirects_to_history(app, auth_client):
    source_id = insert_source(app)
    draft_id = insert_item(app, source_id, status="published", post_text="Publicado")
    token = get_csrf(auth_client, "/history")
    response = auth_client.post(f"/drafts/{draft_id}", data={"text": "cambio", "csrf_token": token})
    assert response.status_code == 302
    assert response.headers["Location"] == "/history"
    assert fetch_items(app)[0]["post_text"] == "Publicado"


def test_save_draft_404_for_unknown_item(auth_client):
    token = get_csrf(auth_client, "/")
    response = auth_client.post("/drafts/424242", data={"text": "x", "csrf_token": token})
    assert response.status_code == 404
    assert "Página no encontrada" in response.get_data(as_text=True)


def test_open_draft_redirects_to_official_intent_and_marks_opened(app, auth_client):
    source_id = insert_source(app, name="Blog")
    draft_id = insert_item(app, source_id, post_text="antiguo")
    token = get_csrf(auth_client, "/")
    text = "Nuevo titular 🎬\n\nhttps://example.com/post-1?utm=1&x=2 #nota"

    response = auth_client.post(
        f"/drafts/{draft_id}/open", data={"text": text, "csrf_token": token}
    )
    assert response.status_code == 303
    location = response.headers["Location"]
    assert location == posting.intent_url(text)
    assert location.startswith("https://x.com/intent/post?text=")
    assert parse_qs(urlsplit(location).query)["text"] == [text]
    assert " " not in location and "#" not in location.split("?", 1)[1]

    draft = fetch_items(app)[0]
    assert draft["status"] == "opened"
    assert draft["opened_at"] is not None
    assert draft["post_text"] == text
    assert draft["published_at_manual"] is None
    logs = fetch_logs(app)
    assert any("Compositor de X abierto" in log["message"] and log["item_id"] == draft_id for log in logs)

    html = auth_client.get("/").get_data(as_text=True)
    assert f'id="draft-{draft_id}"' in html
    assert "Abierto en X · confirma" in html
    assert "Ya lo publiqué" in html
    assert "Se abrió el compositor de X." in html


@pytest.mark.parametrize(
    "text, expected_error",
    [
        ("", "El texto no puede estar vacío."),
        ("a" * 281, "281 caracteres"),
        ("🎬" * 141, "282 caracteres"),  # cada emoji cuenta 2
        ("x" * 257 + " https://example.com/" + "y" * 150, "281 caracteres"),  # URL = 23
    ],
)
def test_open_draft_rejects_invalid_text_and_keeps_it_for_editing(app, auth_client, text, expected_error):
    source_id = insert_source(app)
    draft_id = insert_item(app, source_id, post_text="Texto previo")
    token = get_csrf(auth_client, "/")

    response = auth_client.post(
        f"/drafts/{draft_id}/open", data={"text": text, "csrf_token": token}
    )
    assert response.status_code == 302
    assert response.headers["Location"] == f"/#draft-{draft_id}"
    page = auth_client.get(response.headers["Location"]).get_data(as_text=True)
    assert expected_error in page
    assert "280" in page

    draft = fetch_items(app)[0]
    assert draft["status"] == "pending" and draft["opened_at"] is None
    # Lo que la persona había escrito se conserva si cabe en la base; si envía
    # el texto vacío se mantiene el borrador anterior para no perderlo.
    if not text.strip():
        assert draft["post_text"] == "Texto previo"
    elif len(text.strip()) <= 2000:
        assert draft["post_text"] == text.strip()


def test_open_draft_accepts_exactly_280(app, auth_client):
    source_id = insert_source(app)
    draft_id = insert_item(app, source_id)
    token = get_csrf(auth_client, "/")
    text = "x" * 256 + " https://example.com/" + "y" * 150
    assert posting.x_length(text) == 280
    response = auth_client.post(f"/drafts/{draft_id}/open", data={"text": text, "csrf_token": token})
    assert response.status_code == 303
    assert response.headers["Location"] == posting.intent_url(text)


def test_open_draft_too_long_is_not_saved(app, auth_client):
    source_id = insert_source(app)
    draft_id = insert_item(app, source_id, post_text="Original")
    token = get_csrf(auth_client, "/")
    huge = "x" * 1900 + " " + "y" * 200  # 2101 > 2000
    response = auth_client.post(f"/drafts/{draft_id}/open", data={"text": huge, "csrf_token": token})
    assert response.status_code == 302
    page = auth_client.get(response.headers["Location"]).get_data(as_text=True)
    assert "demasiado largo" in page
    assert fetch_items(app)[0]["post_text"] == "Original"
    assert fetch_items(app)[0]["status"] == "pending"


def test_open_draft_on_already_published_goes_to_history(app, auth_client):
    source_id = insert_source(app)
    draft_id = insert_item(app, source_id, status="discarded", post_text="x")
    token = get_csrf(auth_client, "/history")
    response = auth_client.post(f"/drafts/{draft_id}/open", data={"text": "x", "csrf_token": token})
    assert response.status_code == 302
    assert response.headers["Location"] == "/history"
    assert fetch_items(app)[0]["status"] == "discarded"


def test_mark_published_from_pending(app, auth_client):
    source_id = insert_source(app, name="Blog")
    draft_id = insert_item(app, source_id, post_text="viejo")
    token = get_csrf(auth_client, "/")

    response = auth_client.post(
        f"/drafts/{draft_id}/published", data={"text": "Texto final\n\nhttps://example.com/post-1", "csrf_token": token}
    )
    assert response.status_code == 302
    assert response.headers["Location"] == "/"
    page = auth_client.get("/").get_data(as_text=True)
    assert "Marcado como publicado. ¡Bien hecho!" in page
    assert "Texto final" not in page  # ya no está en el panel de borradores

    draft = fetch_items(app)[0]
    assert draft["status"] == "published"
    assert draft["post_text"] == "Texto final\n\nhttps://example.com/post-1"
    assert draft["published_at_manual"] is not None
    assert draft["opened_at"] is not None
    assert draft["discarded_at"] is None
    assert any("Publicación confirmada manualmente" in log["message"] for log in fetch_logs(app))

    history = auth_client.get("/history").get_data(as_text=True)
    assert "Texto final" in history
    assert "Publicado" in history


def test_mark_published_from_opened_preserves_opened_at(app, auth_client):
    source_id = insert_source(app)
    draft_id = insert_item(
        app, source_id, status="opened", opened_at="2026-12-21T10:00:00Z", post_text="Hola"
    )
    token = get_csrf(auth_client, "/")
    response = auth_client.post(f"/drafts/{draft_id}/published", data={"text": "Hola", "csrf_token": token})
    assert response.status_code == 302
    draft = fetch_items(app)[0]
    assert draft["status"] == "published"
    assert draft["opened_at"] == "2026-12-21T10:00:00Z"


@pytest.mark.parametrize("text", ["", "x" * 281, "x" * 3000])
def test_mark_published_validates_text(app, auth_client, text):
    source_id = insert_source(app)
    draft_id = insert_item(app, source_id, status="opened", post_text="Original")
    token = get_csrf(auth_client, "/")
    response = auth_client.post(f"/drafts/{draft_id}/published", data={"text": text, "csrf_token": token})
    assert response.status_code == 302
    assert response.headers["Location"] == f"/#draft-{draft_id}"
    page = auth_client.get(response.headers["Location"]).get_data(as_text=True)
    assert "flash-error" in page
    draft = fetch_items(app)[0]
    assert draft["status"] == "opened"
    assert draft["published_at_manual"] is None
    if not text.strip():
        assert draft["post_text"] == "Original"
    elif len(text.strip()) <= 2000:
        assert draft["post_text"] == text.strip()
    else:
        assert draft["post_text"] == "Original"


def test_mark_published_on_non_pending_item(app, auth_client):
    source_id = insert_source(app)
    draft_id = insert_item(app, source_id, status="published", published_at_manual="2026-12-21T10:00:00Z")
    token = get_csrf(auth_client, "/history")
    response = auth_client.post(f"/drafts/{draft_id}/published", data={"text": "Hola", "csrf_token": token})
    assert response.status_code == 302
    assert response.headers["Location"] == f"/#draft-{draft_id}"


def test_discard_draft(app, auth_client):
    source_id = insert_source(app, name="Blog")
    draft_id = insert_item(app, source_id, post_text="Hola\n\nhttps://example.com/post-1")
    token = get_csrf(auth_client, "/")

    response = auth_client.post(f"/drafts/{draft_id}/discard", data={"csrf_token": token})
    assert response.status_code == 302
    assert response.headers["Location"] == "/"
    page = auth_client.get("/").get_data(as_text=True)
    assert "Borrador descartado." in page
    assert "Entrada de prueba" not in page

    draft = fetch_items(app)[0]
    assert draft["status"] == "discarded"
    assert draft["discarded_at"] is not None
    assert any("Borrador descartado" in log["message"] for log in fetch_logs(app))

    history = auth_client.get("/history").get_data(as_text=True)
    assert "Entrada de prueba" in history
    assert "Descartado" in history
    assert "Volver a borrador" in history


def test_discard_already_discarded_reports_error(app, auth_client):
    source_id = insert_source(app)
    draft_id = insert_item(app, source_id, status="discarded", discarded_at="2026-12-21T10:00:00Z")
    token = get_csrf(auth_client, "/history")
    response = auth_client.post(f"/drafts/{draft_id}/discard", data={"csrf_token": token})
    assert response.status_code == 302
    page = auth_client.get(response.headers["Location"]).get_data(as_text=True)
    assert "ya no está pendiente" in page
    assert auth_client.get("/history").get_data(as_text=True).count("Descartado") >= 1


@pytest.mark.parametrize("status", ["published", "discarded"])
def test_restore_draft_puts_it_back_in_pending(app, auth_client, status):
    source_id = insert_source(app)
    draft_id = insert_item(
        app,
        source_id,
        status=status,
        post_text="Texto para recuperar\n\nhttps://example.com/post-1",
        opened_at="2026-12-20T09:00:00Z",
        published_at_manual="2026-12-21T10:00:00Z",
        discarded_at="2026-12-21T11:00:00Z",
    )
    token = get_csrf(auth_client, "/history")
    response = auth_client.post(f"/drafts/{draft_id}/restore", data={"csrf_token": token})
    assert response.status_code == 302
    assert response.headers["Location"] == "/"
    page = auth_client.get("/").get_data(as_text=True)
    assert "Borrador restaurado en la cola de pendientes." in page
    assert "Texto para recuperar" in page

    draft = fetch_items(app)[0]
    assert draft["status"] == "pending"
    assert draft["opened_at"] is None
    assert draft["published_at_manual"] is None
    assert draft["discarded_at"] is None
    assert draft["post_text"] == "Texto para recuperar\n\nhttps://example.com/post-1"
    assert any("Borrador restaurado" in log["message"] for log in fetch_logs(app))


def test_restore_requires_published_or_discarded(app, auth_client):
    source_id = insert_source(app)
    draft_id = insert_item(app, source_id, status="pending")
    token = get_csrf(auth_client, "/")
    response = auth_client.post(f"/drafts/{draft_id}/restore", data={"csrf_token": token})
    assert response.status_code == 302
    assert response.headers["Location"] == "/history"
    page = auth_client.get("/history").get_data(as_text=True)
    assert "Solo se pueden restaurar" in page
    assert fetch_items(app)[0]["status"] == "pending"


# ---------------------------------------------------------------------------
# Historial
# ---------------------------------------------------------------------------


def test_history_lists_finished_items_and_activity_log(app, auth_client):
    source_id = insert_source(app, name="Mi blog")
    insert_item(app, source_id, guid="g-pub", title="Publicada", status="published", published_at_manual="2026-12-21T10:00:00Z")
    insert_item(app, source_id, guid="g-dis", title="Descartada", status="discarded", discarded_at="2026-12-20T10:00:00Z")
    insert_item(app, source_id, guid="g-pen", title="Sigue pendiente", status="pending")
    insert_item(app, source_id, guid="g-ign", title="Línea base", status="ignored")
    db = connect(app.config["DB_PATH"])
    try:
        db.execute(
            "INSERT INTO logs (ts, level, message, source_id) VALUES (?, 'INFO', 'Primer evento', ?)",
            ("2026-12-20T08:00:00Z", source_id),
        )
        db.execute(
            "INSERT INTO logs (ts, level, message, source_id) VALUES (?, 'ERROR', 'Segundo evento', ?)",
            ("2026-12-21T08:00:00Z", source_id),
        )
        db.commit()
    finally:
        db.close()

    html = auth_client.get("/history").get_data(as_text=True)
    assert "Publicada" in html and "Descartada" in html
    assert "Sigue pendiente" not in html
    assert "Línea base" not in html
    assert "Volver a borrador" in html
    assert "Registro de actividad" in html
    assert "Primer evento" in html and "Segundo evento" in html
    assert "Mi blog" in html
    # Las fechas se muestran en la zona horaria configurada (UTC en tests): 20/12/2026 10:00
    assert "20/12/2026 10:00" in html
    assert "21/12/2026 10:00" in html
    # El evento más reciente aparece antes que el antiguo.
    assert html.index("Segundo evento") < html.index("Primer evento")
    # Los enlaces externos se abren sin filtrar referrer.
    assert 'rel="noopener noreferrer"' in html


def test_history_empty_state(auth_client):
    html = auth_client.get("/history").get_data(as_text=True)
    assert "Todavía no has marcado ningún borrador" in html
    assert "Sin actividad todavía." in html


def test_activity_log_is_bounded(app, auth_client):
    db = connect(app.config["DB_PATH"])
    try:
        for n in range(520):
            db.execute(
                "INSERT INTO logs (ts, level, message) VALUES (?, 'INFO', ?)",
                (now_iso(), f"evento {n}"),
            )
        db.commit()
    finally:
        db.close()
    source_id = insert_source(app)
    token = get_csrf(auth_client, "/sources")
    auth_client.post(f"/sources/{source_id}/toggle", data={"csrf_token": token})
    assert _count(app, "logs") == 500
    html = auth_client.get("/history").get_data(as_text=True)
    assert "Fuente pausada" in html
    assert "evento 0" not in html


# ---------------------------------------------------------------------------
# Fuentes
# ---------------------------------------------------------------------------


def test_sources_list_shows_status_and_controls(app, auth_client):
    now = now_iso()
    rss_id = insert_source(
        app, name="Blog activo", platform="rss", feed_url="https://blog.example/feed",
        baseline_done=1, next_check_at=now, last_checked_at="2026-12-21T10:00:00Z",
        last_success_at="2026-12-21T10:00:00Z",
    )
    paused_id = insert_source(
        app, name="Canal pausado", platform="youtube",
        feed_url=feeds.YOUTUBE_FEED_URL + "?channel_id=" + CHANNEL_ID,
        enabled=0, baseline_done=0, last_error="El servidor respondió HTTP 404.",
        failures=3, last_checked_at="2026-12-21T11:00:00Z",
    )
    waiting_id = insert_source(
        app, name="Blog recién añadido", platform="rss",
        feed_url="https://nuevo.example/feed", baseline_done=0,
    )
    insert_item(app, rss_id, guid="g-1", status="pending")
    insert_item(app, rss_id, guid="g-2", status="opened", opened_at="2026-12-21T10:00:00Z")
    insert_item(app, rss_id, guid="g-3", status="published", published_at_manual="2026-12-21T10:00:00Z")

    html = auth_client.get("/sources").get_data(as_text=True)
    assert "Blog activo" in html and "Canal pausado" in html
    assert "YouTube" in html and "RSS" in html
    assert "https://blog.example/feed" in html
    assert "https://www.youtube.com/feeds/videos.xml?channel_id=" + CHANNEL_ID in html
    assert "Pausada" in html
    assert "Último error: El servidor respondió HTTP 404." in html
    assert "Fallos seguidos: 3" in html
    assert "Blog recién añadido" in html
    assert "Esperando la primera comprobación" in html
    assert "Última comprobación: nunca" in html
    assert f'action="/sources/{waiting_id}/test"' in html
    assert "Última comprobación: 21/12/2026 10:00" in html
    assert "Última correcta: 21/12/2026 10:00" in html
    assert f'action="/sources/{rss_id}/check"' in html
    assert f'action="/sources/{rss_id}/test"' in html
    assert f'href="/sources/{rss_id}/edit"' in html
    assert f'action="/sources/{rss_id}/toggle"' in html
    assert f'action="/sources/{paused_id}/toggle"' in html
    assert f'action="/sources/{paused_id}/delete"' in html
    # Contadores por fuente.
    assert "<strong>2</strong> pendientes" in html
    assert "<strong>1</strong> publicados" in html
    # El botón de comprobar está deshabilitado en la fuente pausada.
    check_buttons = html.split(f'action="/sources/{paused_id}/check"', 1)[1].split("</button>", 1)[0]
    assert "disabled" in check_buttons


def test_sources_empty_state(auth_client):
    html = auth_client.get("/sources").get_data(as_text=True)
    assert "Todavía no hay fuentes" in html
    assert "Añadir la primera fuente" in html


def test_new_source_rss_form_and_creation(app, auth_client):
    page = auth_client.get("/sources/new")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert "Añadir fuente" in html
    assert 'value="rss"' in html and 'value="youtube"' in html
    assert "{title}" in html and "{link}" in html and "{summary}" in html
    token = extract_csrf(page)

    response = auth_client.post(
        "/sources/new",
        data={
            "name": "  Mi blog  ",
            "platform": "rss",
            "feed_input": "  https://blog.example/feed.xml  ",
            "template": "  {title}\n\n{link}  ",
            "csrf_token": token,
        },
    )
    assert response.status_code == 302
    assert response.headers["Location"] == "/sources"
    page = auth_client.get("/sources").get_data(as_text=True)
    assert "Fuente añadida." in page
    assert "Mi blog" in page

    items = fetch_items(app)
    assert items == []
    db = connect(app.config["DB_PATH"])
    try:
        source = db.execute("SELECT * FROM sources").fetchone()
    finally:
        db.close()
    assert source["name"] == "Mi blog"
    assert source["platform"] == "rss"
    assert source["feed_url"] == "https://blog.example/feed.xml"
    assert source["template"] == "{title}\n\n{link}"
    assert source["enabled"] == 1
    assert source["baseline_done"] == 0
    assert source["next_check_at"] is not None
    assert source["created_at"] is not None
    logs = fetch_logs(app)
    assert any("Fuente añadida: Mi blog (rss)." in log["message"] and log["source_id"] == source["id"] for log in logs)


def test_new_source_uses_platform_default_template_when_blank(app, auth_client):
    token = get_csrf(auth_client, "/sources/new")
    response = auth_client.post(
        "/sources/new",
        data={"name": "Blog", "platform": "rss", "feed_input": "https://blog.example/feed", "template": "", "csrf_token": token},
    )
    assert response.status_code == 302
    db = connect(app.config["DB_PATH"])
    try:
        source = db.execute("SELECT * FROM sources").fetchone()
    finally:
        db.close()
    assert source["template"] == posting.DEFAULT_TEMPLATES["rss"]


@pytest.mark.parametrize(
    "overrides, expected_error",
    [
        ({"name": ""}, "Ponle un nombre a la fuente"),
        ({"name": "x" * 101}, "demasiado largo"),
        ({"platform": "otra"}, "Tipo de fuente no válido"),
        ({"feed_input": ""}, "Indica la URL del feed"),
        ({"feed_input": "ftp://example.com/feed"}, "http:// o https://"),
        ({"feed_input": "https://example.com/feed con espacio"}, "no puede contener espacios"),
        ({"template": "Hola {desconocido}"}, "Campo desconocido «{desconocido}»"),
        ({"template": "Hola {title!r}"}, "No se admiten formatos ni conversiones"),
        ({"template": "Hola {title"}, "no es válida"),
        ({"template": "{0} {title}"}, "posiciones vacías ni numeradas"),
    ],
)
def test_new_source_validation_errors_rerender_form(app, auth_client, overrides, expected_error):
    token = get_csrf(auth_client, "/sources/new")
    data = {
        "name": "Blog",
        "platform": "rss",
        "feed_input": "https://blog.example/feed",
        "template": "{title}\n\n{link}",
        "csrf_token": token,
    }
    data.update(overrides)
    response = auth_client.post("/sources/new", data=data)
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert expected_error in html
    assert "Añadir fuente" in html
    assert _count(app, "sources") == 0


def test_new_source_duplicate_feed_is_rejected(app, auth_client):
    insert_source(app, feed_url="https://blog.example/feed")
    token = get_csrf(auth_client, "/sources/new")
    response = auth_client.post(
        "/sources/new",
        data={"name": "Otro nombre", "platform": "rss", "feed_input": "https://blog.example/feed", "template": "", "csrf_token": token},
    )
    assert response.status_code == 200
    assert "Ya existe una fuente con ese feed." in response.get_data(as_text=True)
    assert _count(app, "sources") == 1


def test_new_youtube_source_resolves_handle_and_uses_shorts_option(app, auth_client, monkeypatch):
    resolved = []

    def fake_resolve(raw):
        resolved.append(raw)
        return CHANNEL_ID

    monkeypatch.setattr(feeds, "resolve_youtube_input", fake_resolve)
    token = get_csrf(auth_client, "/sources/new")

    # Sin marcar "Incluir Shorts": feed de vídeos largos (playlist UULF…).
    response = auth_client.post(
        "/sources/new",
        data={"name": "Canal sin Shorts", "platform": "youtube", "feed_input": "@micanal", "template": "", "csrf_token": token},
    )
    assert response.status_code == 302
    assert resolved == ["@micanal"]
    db = connect(app.config["DB_PATH"])
    try:
        rows = db.execute("SELECT * FROM sources ORDER BY id").fetchall()
    finally:
        db.close()
    first = rows[0]
    assert first["platform"] == "youtube"
    assert first["feed_url"] == "https://www.youtube.com/feeds/videos.xml?playlist_id=UULF" + CHANNEL_ID[2:]
    assert first["template"] == posting.DEFAULT_TEMPLATES["youtube"]

    # Con Shorts: feed normal del canal.
    response = auth_client.post(
        "/sources/new",
        data={
            "name": "Canal completo",
            "platform": "youtube",
            "feed_input": f"https://www.youtube.com/channel/{CHANNEL_ID}",
            "template": "🎬 {title} {link}",
            "include_shorts": "1",
            "csrf_token": token,
        },
    )
    assert response.status_code == 302
    db = connect(app.config["DB_PATH"])
    try:
        rows = db.execute("SELECT * FROM sources ORDER BY id").fetchall()
    finally:
        db.close()
    assert len(rows) == 2
    assert rows[1]["feed_url"] == "https://www.youtube.com/feeds/videos.xml?channel_id=" + CHANNEL_ID
    assert rows[1]["template"] == "🎬 {title} {link}"
    # Los dos feeds son distintos, así que se permite la segunda fuente.
    assert resolved == ["@micanal", f"https://www.youtube.com/channel/{CHANNEL_ID}"]


def test_new_youtube_source_reports_resolution_errors(app, auth_client, monkeypatch):
    def fake_resolve(raw):
        raise feeds.FeedError("No se encontró el ID del canal para @nadie.")

    monkeypatch.setattr(feeds, "resolve_youtube_input", fake_resolve)
    token = get_csrf(auth_client, "/sources/new")
    response = auth_client.post(
        "/sources/new",
        data={"name": "Canal", "platform": "youtube", "feed_input": "@nadie", "template": "", "csrf_token": token},
    )
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "No se encontró el ID del canal para @nadie." in html
    assert 'value="@nadie"' in html
    assert _count(app, "sources") == 0


def test_edit_source(app, auth_client):
    source_id = insert_source(app, name="Nombre viejo", feed_url="https://blog.example/feed")
    page = auth_client.get(f"/sources/{source_id}/edit")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert 'value="Nombre viejo"' in html
    assert "https://blog.example/feed" in html
    assert "Guardar cambios" in html
    token = extract_csrf(page)

    # El feed no se puede cambiar desde la edición.
    response = auth_client.post(
        f"/sources/{source_id}/edit",
        data={"name": "Nombre nuevo", "template": "{title} — {link}", "feed_input": "https://otro.example/feed", "csrf_token": token},
    )
    assert response.status_code == 302
    assert response.headers["Location"] == "/sources"
    source = fetch_source(app, source_id)
    assert source["name"] == "Nombre nuevo"
    assert source["template"] == "{title} — {link}"
    assert source["feed_url"] == "https://blog.example/feed"
    page = auth_client.get("/sources").get_data(as_text=True)
    assert "Fuente actualizada." in page
    assert "Nombre nuevo" in page


def test_edit_source_blank_template_falls_back_to_default_for_its_platform(app, auth_client):
    source_id = insert_source(app, platform="youtube", feed_url=feeds.YOUTUBE_FEED_URL + "?channel_id=" + CHANNEL_ID, template="personalizada {title}")
    token = get_csrf(auth_client, f"/sources/{source_id}/edit")
    response = auth_client.post(
        f"/sources/{source_id}/edit", data={"name": "Canal", "template": "   ", "csrf_token": token}
    )
    assert response.status_code == 302
    assert fetch_source(app, source_id)["template"] == posting.DEFAULT_TEMPLATES["youtube"]


def test_edit_source_validation_errors(app, auth_client):
    source_id = insert_source(app, name="Original", template="Plantilla original {title} {link}")
    token = get_csrf(auth_client, f"/sources/{source_id}/edit")

    response = auth_client.post(
        f"/sources/{source_id}/edit", data={"name": "Otro", "template": "{inventado}", "csrf_token": token}
    )
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Campo desconocido «{inventado}»" in html
    assert 'value="Otro"' in html  # conserva lo escrito

    response = auth_client.post(
        f"/sources/{source_id}/edit", data={"name": "   ", "template": "{title} {link}", "csrf_token": token}
    )
    assert response.status_code == 200
    assert "El nombre no puede estar vacío." in response.get_data(as_text=True)

    source = fetch_source(app, source_id)
    assert source["name"] == "Original"
    assert source["template"] == "Plantilla original {title} {link}"


def test_source_edit_404(auth_client):
    response = auth_client.get("/sources/9999/edit")
    assert response.status_code == 404
    assert "Página no encontrada" in response.get_data(as_text=True)


def test_source_check_marks_it_due_and_worker_picks_it_up(app, auth_client, monkeypatch):
    future = "2999-01-01T00:00:00Z"
    source_id = insert_source(app, baseline_done=1, next_check_at=future)
    token = get_csrf(auth_client, "/sources")

    response = auth_client.post(f"/sources/{source_id}/check", data={"csrf_token": token})
    assert response.status_code == 302
    assert response.headers["Location"] == "/sources"
    page = auth_client.get("/sources").get_data(as_text=True)
    assert "Comprobación programada." in page

    due_at = fetch_source(app, source_id)["next_check_at"]
    assert due_at != future

    body = rss_bytes([rss_item("Recién publicada", "https://blog.example/nueva", "g-nueva")])
    calls = []

    def fake_fetch(url, **kwargs):
        calls.append(url)
        return feeds.FetchResult(body=body, etag='"nuevo"')

    monkeypatch.setattr(feeds, "fetch_feed", fake_fetch)
    with app.app_context():
        worker.process_due_sources()
    assert calls == ["https://example.com/feed.xml"]
    pending = fetch_items(app, status="pending")
    assert [i["title"] for i in pending] == ["Recién publicada"]
    assert "Recién publicada" in auth_client.get("/").get_data(as_text=True)


def test_source_check_on_paused_source_is_rejected(app, auth_client):
    source_id = insert_source(app, enabled=0, next_check_at=None)
    token = get_csrf(auth_client, "/sources")
    response = auth_client.post(f"/sources/{source_id}/check", data={"csrf_token": token})
    assert response.status_code == 302
    page = auth_client.get("/sources").get_data(as_text=True)
    assert "La fuente está pausada" in page
    assert fetch_source(app, source_id)["next_check_at"] is None


def test_source_test_creates_draft_with_latest_entry(app, auth_client, monkeypatch):
    source_id = insert_source(app, baseline_done=0, next_check_at=None)
    body = rss_bytes(
        [
            rss_item("Última entrada", "https://blog.example/ultima", "g-ultima"),
            rss_item("Entrada anterior", "https://blog.example/anterior", "g-anterior"),
        ]
    )

    def fake_fetch(url, **kwargs):
        assert kwargs.get("etag") is None and kwargs.get("last_modified") is None
        return feeds.FetchResult(body=body, etag='"e"')

    monkeypatch.setattr(feeds, "fetch_feed", fake_fetch)
    token = get_csrf(auth_client, "/sources")
    response = auth_client.post(f"/sources/{source_id}/test", data={"csrf_token": token})
    assert response.status_code == 302
    draft = fetch_items(app, status="pending")[0]
    assert response.headers["Location"] == f"/#draft-{draft['id']}"

    page = auth_client.get(response.headers["Location"]).get_data(as_text=True)
    assert "Borrador de prueba creado con la última entrada del feed." in page
    assert "Última entrada" in page
    assert "Entrada anterior" not in page

    items = fetch_items(app)
    assert [(i["guid"], i["status"]) for i in items] == [("g-anterior", "ignored"), ("g-ultima", "pending")]
    source = fetch_source(app, source_id)
    assert source["baseline_done"] == 1


def test_source_test_reports_errors(app, auth_client, monkeypatch):
    source_id = insert_source(app)

    def failing_fetch(url, **kwargs):
        raise feeds.FeedError("El servidor respondió HTTP 500.")

    monkeypatch.setattr(feeds, "fetch_feed", failing_fetch)
    token = get_csrf(auth_client, "/sources")
    response = auth_client.post(f"/sources/{source_id}/test", data={"csrf_token": token})
    assert response.status_code == 302
    assert response.headers["Location"] == "/sources"
    page = auth_client.get("/sources").get_data(as_text=True)
    assert "No se pudo leer el feed: El servidor respondió HTTP 500." in page
    assert fetch_items(app) == []
    assert any("Prueba manual fallida" in log["message"] for log in fetch_logs(app))


def test_source_toggle_pause_and_resume(app, auth_client):
    source_id = insert_source(app, name="Mi blog", enabled=1, next_check_at=None)
    token = get_csrf(auth_client, "/sources")

    response = auth_client.post(f"/sources/{source_id}/toggle", data={"csrf_token": token})
    assert response.status_code == 302
    page = auth_client.get("/sources").get_data(as_text=True)
    assert "Fuente pausada." in page
    assert fetch_source(app, source_id)["enabled"] == 0
    assert any("Fuente pausada: Mi blog." in log["message"] for log in fetch_logs(app))

    response = auth_client.post(f"/sources/{source_id}/toggle", data={"csrf_token": token})
    page = auth_client.get("/sources").get_data(as_text=True)
    assert "Fuente reactivada" in page
    source = fetch_source(app, source_id)
    assert source["enabled"] == 1
    assert source["next_check_at"] is not None
    assert any("Fuente reactivada: Mi blog." in log["message"] for log in fetch_logs(app))


def test_delete_source_removes_it_and_cascades_items(app, auth_client):
    source_id = insert_source(app, name="Para borrar")
    other_id = insert_source(app, name="Se queda", feed_url="https://example.com/otro")
    insert_item(app, source_id, guid="g-1", status="pending")
    insert_item(app, source_id, guid="g-2", status="published", published_at_manual="2026-12-21T10:00:00Z")
    insert_item(app, other_id, guid="g-3", status="pending")
    db = connect(app.config["DB_PATH"])
    try:
        db.execute("INSERT INTO logs (ts, level, message, source_id) VALUES (?, 'INFO', 'Fuente añadida', ?)", (now_iso(), source_id))
        db.commit()
    finally:
        db.close()
    token = get_csrf(auth_client, "/sources")

    response = auth_client.post(f"/sources/{source_id}/delete", data={"csrf_token": token})
    assert response.status_code == 302
    assert response.headers["Location"] == "/sources"
    page = auth_client.get("/sources").get_data(as_text=True)
    assert "Fuente eliminada" in page
    assert "Para borrar" not in page
    assert "Se queda" in page

    remaining = fetch_items(app)
    assert [(i["source_id"], i["guid"]) for i in remaining] == [(other_id, "g-3")]
    assert fetch_source(app, source_id) is None
    # El registro de actividad se conserva para auditoría y no rompe el historial.
    assert any(log["message"] == "Fuente añadida" and log["source_id"] == source_id for log in fetch_logs(app))
    assert auth_client.get("/history").status_code == 200


# ---------------------------------------------------------------------------
# Errores y detalles
# ---------------------------------------------------------------------------


def test_unknown_route_renders_spanish_404(auth_client):
    response = auth_client.get("/no-existe")
    assert response.status_code == 404
    html = response.get_data(as_text=True)
    assert "Página no encontrada" in html
    assert "Volver a borradores" in html
    assert "X-Frame-Options" in response.headers


def test_unknown_route_for_anonymous_shows_login_link(client):
    response = client.get("/no-existe")
    assert response.status_code == 404
    html = response.get_data(as_text=True)
    assert "Ir a la pantalla de entrada" in html


def test_method_not_allowed_is_spanish(auth_client):
    response = auth_client.get("/logout")
    assert response.status_code == 405
    assert "Método no permitido" in response.get_data(as_text=True)


def test_static_files_are_served_without_auth(client):
    css = client.get("/static/style.css")
    assert css.status_code == 200
    assert css.mimetype == "text/css"
    js = client.get("/static/app.js")
    assert js.status_code == 200
    assert "280" in js.get_data(as_text=True)
    theme = client.get("/static/theme.js")
    assert theme.status_code == 200
    assert "publicarx-theme" in theme.get_data(as_text=True)


def test_favicon_404_is_not_a_server_error(client):
    response = client.get("/favicon.ico")
    assert response.status_code == 404
