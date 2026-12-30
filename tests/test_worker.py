from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone

from publicarx import feeds, notify, posting, worker
from publicarx.db import connect, get_db
from tests.support import (
    CHANNEL_ID,
    fetch_items,
    fetch_logs,
    fetch_source,
    insert_item,
    insert_source,
    rss_bytes,
    rss_item,
)


def _feed_result(body: bytes, *, etag='"etag-1"', last_modified="Mon, 21 Dec 2026 10:00:00 GMT"):
    return feeds.FetchResult(body=body, etag=etag, last_modified=last_modified)


def _patch_fetch(monkeypatch, result):
    calls = []

    def fake_fetch(url, **kwargs):
        calls.append({"url": url, **kwargs})
        if isinstance(result, Exception):
            raise result
        if callable(result):
            return result(url, **kwargs)
        return result

    monkeypatch.setattr(feeds, "fetch_feed", fake_fetch)
    return calls


def _patch_notify(monkeypatch):
    sent = []
    monkeypatch.setattr(worker, "notify_new_drafts", lambda items: sent.append(list(items)))
    return sent


# ---------------------------------------------------------------------------
# Línea base y borradores nuevos
# ---------------------------------------------------------------------------


def test_first_check_registers_baseline_as_ignored_without_drafts(app, monkeypatch):
    source_id = insert_source(app, baseline_done=0)
    body = rss_bytes(
        [
            rss_item("Antigua 1", "https://example.com/1", "g-1"),
            rss_item("Antigua 2", "https://example.com/2", "g-2"),
        ]
    )
    calls = _patch_fetch(monkeypatch, _feed_result(body))
    sent = _patch_notify(monkeypatch)

    with app.app_context():
        worker.process_source(source_id)

    items = fetch_items(app)
    assert [(i["guid"], i["status"]) for i in items] == [("g-1", "ignored"), ("g-2", "ignored")]
    assert all(i["post_text"] is None for i in items)
    source = fetch_source(app, source_id)
    assert source["baseline_done"] == 1
    assert source["etag"] == '"etag-1"'
    assert source["last_modified"] == "Mon, 21 Dec 2026 10:00:00 GMT"
    assert source["last_error"] is None
    assert source["consecutive_failures"] == 0
    assert source["last_checked_at"] and source["last_success_at"]
    assert source["next_check_at"] > source["last_checked_at"]
    assert not sent
    assert any("Línea base registrada: 2" in log["message"] for log in fetch_logs(app))


def test_new_entry_after_baseline_creates_draft_and_notifies(app, monkeypatch):
    source_id = insert_source(app, baseline_done=1)
    insert_item(app, source_id, guid="g-old", title="Antigua", status="ignored", post_text=None)
    body = rss_bytes(
        [
            rss_item("Nueva", "https://example.com/nueva", "g-new", published="Mon, 21 Dec 2026 12:00:00 GMT"),
            rss_item("Antigua", "https://example.com/old", "g-old"),
        ]
    )
    _patch_fetch(monkeypatch, _feed_result(body))
    sent = _patch_notify(monkeypatch)

    with app.app_context():
        worker.process_source(source_id)

    items = fetch_items(app)
    by_guid = {i["guid"]: i for i in items}
    assert len(items) == 2
    assert by_guid["g-old"]["status"] == "ignored"
    new = by_guid["g-new"]
    assert new["status"] == "pending"
    assert new["post_text"] == "📰 Nueva\n\nResumen de prueba\n\nhttps://example.com/nueva"
    assert new["title"] == "Nueva"
    assert new["published_at"] == "2026-12-21T12:00:00Z"
    assert len(sent) == 1 and len(sent[0]) == 1
    assert sent[0][0]["id"] == new["id"]
    assert sent[0][0]["source_name"] == "Blog"
    assert sent[0][0]["post_text"] == new["post_text"]
    assert any("1 borrador(es) nuevo(s)" in log["message"] for log in fetch_logs(app))


def test_youtube_new_entries_use_youtube_template_and_ordered_oldest_first(app, monkeypatch):
    channel_body = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" '
        'xmlns:media="http://search.yahoo.com/mrss/" xmlns="http://www.w3.org/2005/Atom">'
        f"<title>Canal</title><id>yt:channel:{CHANNEL_ID}</id>"
        f'<link rel="self" href="http://www.youtube.com/feeds/videos.xml?channel_id={CHANNEL_ID}"/>'
        + "".join(
            f"<entry><id>yt:video:vid{n}</id><yt:videoId>vid{n}</yt:videoId>"
            f"<title>Vídeo {n}</title>"
            f'<link rel="alternate" href="https://www.youtube.com/watch?v=vid{n}"/>'
            f"<published>2026-12-2{n}T10:00:00+00:00</published>"
            f"<media:group><media:description>Desc {n}</media:description>"
            f'<media:thumbnail url="https://i.ytimg.com/vi/vid{n}/hq.jpg"/></media:group></entry>'
            for n in (3, 2, 1)  # el feed llega de más reciente a más antiguo
        )
        + "</feed>"
    ).encode("utf-8")
    source_id = insert_source(
        app, name="Mi canal", platform="youtube", feed_url=feeds.YOUTUBE_FEED_URL + "?channel_id=" + CHANNEL_ID,
        baseline_done=0,
    )
    calls = _patch_fetch(monkeypatch, _feed_result(channel_body))
    sent = _patch_notify(monkeypatch)

    # Primera pasada: línea base, sin borradores ni avisos.
    with app.app_context():
        worker.process_source(source_id)
    assert {i["status"] for i in fetch_items(app)} == {"ignored"}
    assert not sent

    # Segunda pasada con un vídeo nuevo: se crea un único borrador con la plantilla de YouTube.
    newer = channel_body.replace(
        b"<entry><id>yt:video:vid3</id>",
        b"<entry><id>yt:video:vid4</id><yt:videoId>vid4</yt:videoId><title>V\xc3\xaddeo 4</title>"
        b'<link rel="alternate" href="https://www.youtube.com/watch?v=vid4"/>'
        b"<published>2026-12-24T10:00:00+00:00</published>"
        b"<media:group><media:description>Desc 4</media:description>"
        b'<media:thumbnail url="https://i.ytimg.com/vi/vid4/hq.jpg"/></media:group></entry>'
        b"<entry><id>yt:video:vid3</id>",
    )
    monkeypatch.setattr(feeds, "fetch_feed", lambda url, **kw: _feed_result(newer))
    with app.app_context():
        worker.process_source(source_id)

    pending = fetch_items(app, status="pending")
    assert len(pending) == 1
    assert pending[0]["guid"] == "yt:video:vid4"
    assert pending[0]["post_text"] == "🎬 Vídeo 4\n\nDesc 4\n\nhttps://www.youtube.com/watch?v=vid4"
    assert pending[0]["image_url"] == "https://i.ytimg.com/vi/vid4/hq.jpg"
    assert len(sent) == 1


def test_multiple_new_entries_are_created_oldest_first(app, monkeypatch):
    source_id = insert_source(app, baseline_done=1)
    body = rss_bytes(
        [
            rss_item("Tercera", "https://example.com/3", "g-3"),
            rss_item("Segunda", "https://example.com/2", "g-2"),
            rss_item("Primera", "https://example.com/1", "g-1"),
        ]
    )
    _patch_fetch(monkeypatch, _feed_result(body))
    sent = _patch_notify(monkeypatch)

    with app.app_context():
        worker.process_source(source_id)

    pending = fetch_items(app, status="pending")
    assert [i["guid"] for i in pending] == ["g-1", "g-2", "g-3"]
    assert [i["title"] for i in sent[0]] == ["Primera", "Segunda", "Tercera"]
    assert all("Published" not in i["post_text"] for i in pending)


def test_duplicate_entries_do_not_create_duplicate_drafts(app, monkeypatch):
    source_id = insert_source(app, baseline_done=1)
    insert_item(app, source_id, guid="g-1", title="Ya vista", status="published", post_text="Texto")
    body = rss_bytes([rss_item("Ya vista", "https://example.com/1", "g-1")])
    _patch_fetch(monkeypatch, _feed_result(body))
    sent = _patch_notify(monkeypatch)

    with app.app_context():
        worker.process_source(source_id)

    assert len(fetch_items(app)) == 1
    assert fetch_items(app)[0]["status"] == "published"
    assert not sent


def test_source_without_link_still_gets_title_and_custom_template(app, monkeypatch):
    source_id = insert_source(
        app,
        baseline_done=1,
        template="{title} ({source}, {author}, {published}): {summary} {link}",
    )
    body = rss_bytes(
        [rss_item("Con datos", "https://example.com/x", "g-x", description="Resumen", published="Mon, 21 Dec 2026 12:00:00 GMT")]
    )
    _patch_fetch(monkeypatch, _feed_result(body))

    with app.app_context():
        worker.process_source(source_id)

    draft = fetch_items(app, status="pending")[0]
    assert "Con datos (Blog, , 2026-12-21): Resumen https://example.com/x" in draft["post_text"]
    assert posting.x_length(draft["post_text"]) <= posting.X_LIMIT


def test_long_summary_keeps_full_title_when_creating_draft(app, monkeypatch):
    source_id = insert_source(app, baseline_done=1)
    title = ("Titular completo " * 6).strip()
    summary = ("Descripción larga " * 40).strip()
    body = rss_bytes(
        [rss_item(title, "https://example.com/largo", "g-largo-resumen", description=summary)]
    )
    _patch_fetch(monkeypatch, _feed_result(body))

    with app.app_context():
        worker.process_source(source_id)

    draft = fetch_items(app, status="pending")[0]
    text = draft["post_text"]
    assert posting.x_length(text) <= 280
    title_part, summary_part, link_part = text.split("\n\n")
    assert title_part == f"📰 {title}"
    assert summary_part.startswith("Descripción larga") and summary_part.endswith("…")
    assert link_part == "https://example.com/largo"


def test_long_title_is_trimmed_and_summary_dropped_when_creating_draft(app, monkeypatch):
    source_id = insert_source(app, baseline_done=1)
    long_title = "Titular enorme " * 40
    body = rss_bytes([rss_item(long_title, "https://example.com/largo", "g-largo")])
    _patch_fetch(monkeypatch, _feed_result(body))

    with app.app_context():
        worker.process_source(source_id)

    draft = fetch_items(app, status="pending")[0]
    text = draft["post_text"]
    assert posting.x_length(text) <= 280
    assert text.endswith("https://example.com/largo")
    assert "…" in text
    assert "Resumen de prueba" not in text
    assert text.count("\n\n") == 1


# ---------------------------------------------------------------------------
# 304, errores y reintentos
# ---------------------------------------------------------------------------


def test_not_modified_updates_times_without_touching_items(app, monkeypatch):
    source_id = insert_source(
        app, baseline_done=1, etag='"e1"', last_modified="Mon, 21 Dec 2026 09:00:00 GMT",
        last_error="error viejo", failures=3,
    )
    calls = _patch_fetch(monkeypatch, feeds.FetchResult(not_modified=True))
    sent = _patch_notify(monkeypatch)
    before = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)

    with app.app_context():
        worker.process_source(source_id, now=before)

    assert calls[0]["etag"] == '"e1"'
    assert calls[0]["last_modified"] == "Mon, 21 Dec 2026 09:00:00 GMT"
    source = fetch_source(app, source_id)
    assert source["last_checked_at"] == "2026-12-22T12:00:00Z"
    assert source["last_success_at"] == "2026-12-22T12:00:00Z"
    assert source["last_error"] is None
    assert source["consecutive_failures"] == 0
    assert source["etag"] == '"e1"'
    assert source["last_modified"] == "Mon, 21 Dec 2026 09:00:00 GMT"
    # RSS: 300 s
    assert source["next_check_at"] == "2026-12-22T12:05:00Z"
    assert fetch_items(app) == []
    assert not sent


def test_youtube_interval_is_15_minutes(app, monkeypatch):
    source_id = insert_source(app, platform="youtube", baseline_done=1)
    _patch_fetch(monkeypatch, feeds.FetchResult(not_modified=True))
    now = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
    with app.app_context():
        worker.process_source(source_id, now=now)
    assert fetch_source(app, source_id)["next_check_at"] == "2026-12-22T12:15:00Z"


def test_feed_errors_increment_failures_with_exponential_backoff(app, monkeypatch):
    source_id = insert_source(app, baseline_done=1)
    _patch_fetch(monkeypatch, feeds.FeedError("El servidor respondió HTTP 404."))
    t0 = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)

    expected_delays = [60, 120, 240, 480]
    for attempt, delay in enumerate(expected_delays, start=1):
        now = t0 + timedelta(seconds=sum(expected_delays[: attempt - 1]))
        with app.app_context():
            worker.process_source(source_id, now=now)
        source = fetch_source(app, source_id)
        assert source["consecutive_failures"] == attempt
        assert "HTTP 404" in source["last_error"]
        assert source["last_checked_at"] == now.strftime("%Y-%m-%dT%H:%M:%SZ")
        assert source["next_check_at"] == (now + timedelta(seconds=delay)).strftime("%Y-%m-%dT%H:%M:%SZ")

    # El backoff tiene un tope de 6 horas.
    assert worker.retry_delay(20) == 6 * 3600
    assert worker.retry_delay(1000) == 6 * 3600
    assert worker.retry_delay(1) == 60

    error_logs = [log for log in fetch_logs(app) if log["level"] == "ERROR"]
    assert len(error_logs) == len(expected_delays)
    assert all(log["source_id"] == source_id for log in error_logs)


def test_feed_error_does_not_create_or_remove_drafts(app, monkeypatch):
    source_id = insert_source(app, baseline_done=1)
    existing = insert_item(app, source_id, guid="g-1", status="pending")
    _patch_fetch(monkeypatch, feeds.FeedError("Tiempo de espera agotado"))
    with app.app_context():
        worker.process_source(source_id)
    items = fetch_items(app)
    assert [i["id"] for i in items] == [existing]
    assert items[0]["status"] == "pending"


def test_unexpected_exception_is_captured_as_failure(app, monkeypatch):
    source_id = insert_source(app, baseline_done=1)

    def boom(url, **kwargs):
        raise RuntimeError("sorpresa")

    monkeypatch.setattr(feeds, "fetch_feed", boom)
    with app.app_context():
        worker.process_source(source_id)
    source = fetch_source(app, source_id)
    assert source["consecutive_failures"] == 1
    assert "Error inesperado" in source["last_error"]


def test_invalid_feed_body_counts_as_failure(app, monkeypatch):
    source_id = insert_source(app, baseline_done=1)
    _patch_fetch(monkeypatch, _feed_result(b"<html>no es un feed</html>"))
    with app.app_context():
        worker.process_source(source_id)
    source = fetch_source(app, source_id)
    assert source["consecutive_failures"] == 1
    assert "no parece un feed" in source["last_error"]
    assert fetch_items(app) == []


def test_success_resets_failures_and_clears_error(app, monkeypatch):
    source_id = insert_source(app, baseline_done=1, last_error="fallo", failures=5)
    _patch_fetch(monkeypatch, _feed_result(rss_bytes([])))
    with app.app_context():
        worker.process_source(source_id)
    source = fetch_source(app, source_id)
    assert source["consecutive_failures"] == 0
    assert source["last_error"] is None


def test_failure_on_new_entries_rolls_back_and_keeps_existing_data(app, monkeypatch):
    source_id = insert_source(app, baseline_done=1)
    body = rss_bytes([rss_item("Nueva", "https://example.com/nueva", "g-new")])
    _patch_fetch(monkeypatch, _feed_result(body))
    sent = _patch_notify(monkeypatch)

    real_build = worker.build_post_text

    def failing_build(source, item):
        raise RuntimeError("plantilla rota")

    monkeypatch.setattr(worker, "build_post_text", failing_build)
    with app.app_context():
        worker.process_source(source_id)
    monkeypatch.setattr(worker, "build_post_text", real_build)

    assert fetch_items(app) == []
    source = fetch_source(app, source_id)
    assert source["consecutive_failures"] == 1
    assert "Error al guardar los borradores" in source["last_error"]
    assert not sent


def test_notify_failure_does_not_break_processing(app, monkeypatch):
    source_id = insert_source(app, baseline_done=1)
    _patch_fetch(monkeypatch, _feed_result(rss_bytes([rss_item("Nueva", "https://example.com/nueva", "g-new")])))

    def broken_notify(items):
        raise RuntimeError("telegram caído")

    monkeypatch.setattr(worker, "notify_new_drafts", broken_notify)
    with app.app_context():
        worker.process_source(source_id)
    assert fetch_items(app, status="pending")[0]["guid"] == "g-new"


# ---------------------------------------------------------------------------
# Programación
# ---------------------------------------------------------------------------


def test_process_due_sources_only_checks_enabled_and_due(app, monkeypatch):
    now = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
    due = insert_source(app, name="Toca", feed_url="https://example.com/1", baseline_done=1, next_check_at="2026-12-22T11:59:00Z")
    never = insert_source(app, name="Nunca", feed_url="https://example.com/2", baseline_done=1, next_check_at=None)
    future = insert_source(app, name="Futura", feed_url="https://example.com/3", baseline_done=1, next_check_at="2026-12-22T12:01:00Z")
    disabled = insert_source(app, name="Pausada", feed_url="https://example.com/4", baseline_done=1, enabled=0, next_check_at=None)

    seen = []

    def fake_process(source_id, now=None):
        seen.append(source_id)
        db = get_db()
        db.execute("UPDATE sources SET next_check_at = ? WHERE id = ?", ("2026-12-22T12:05:00Z", source_id))
        db.commit()

    monkeypatch.setattr(worker, "process_source", fake_process)
    with app.app_context():
        count = worker.process_due_sources(now=now)

    assert count == 2
    # Primero las que nunca se han comprobado y luego por fecha de próxima comprobación.
    assert seen == [never, due]
    assert future not in seen and disabled not in seen


def test_start_worker_runs_loop_and_stops(app, monkeypatch):
    calls = []
    done = threading.Event()

    def fake_process_due(now=None):
        calls.append(1)
        done.set()
        return 0

    monkeypatch.setattr(worker, "process_due_sources", fake_process_due)
    monkeypatch.setattr(worker, "POLL_INTERVAL_SECONDS", 0.01)

    stop, thread = worker.start_worker(app)
    assert done.wait(5), "El worker no ejecutó el bucle"
    stop.set()
    thread.join(timeout=5)
    assert not thread.is_alive()
    assert len(calls) >= 1


def test_start_worker_survives_loop_errors(app, monkeypatch):
    attempts = []
    done = threading.Event()

    def flaky_process_due(now=None):
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("fallo temporal")
        done.set()
        return 0

    monkeypatch.setattr(worker, "process_due_sources", flaky_process_due)
    monkeypatch.setattr(worker, "POLL_INTERVAL_SECONDS", 0.01)
    real_wait = threading.Event.wait

    stop = threading.Event()
    orig_class = worker.threading.Event
    created = []

    class FastEvent(orig_class):
        def __init__(self):
            super().__init__()
            created.append(self)

        def wait(self, timeout=None):
            if timeout == 5:
                timeout = 0.01
            return real_wait(self, timeout)

    monkeypatch.setattr(worker.threading, "Event", FastEvent)
    stop, thread = worker.start_worker(app)
    assert done.wait(5), "El worker no se recuperó del error"
    stop.set()
    thread.join(timeout=5)
    assert not thread.is_alive()
    assert len(attempts) >= 2


# ---------------------------------------------------------------------------
# Borrador de prueba
# ---------------------------------------------------------------------------


def test_create_test_draft_uses_newest_entry_and_ignores_the_rest(app, monkeypatch):
    source_id = insert_source(app, baseline_done=0, next_check_at=None)
    body = rss_bytes(
        [
            rss_item("La más reciente", "https://example.com/nueva", "g-new"),
            rss_item("Anterior", "https://example.com/vieja", "g-old"),
        ]
    )
    calls = _patch_fetch(monkeypatch, _feed_result(body))
    now = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)

    with app.app_context():
        item_id, message, ok = worker.create_test_draft(source_id, now=now)

    assert ok is True and item_id
    assert "Borrador de prueba creado" in message
    assert calls[0]["etag"] is None and calls[0]["last_modified"] is None
    items = fetch_items(app)
    # El resto se registra primero como línea base y después el borrador nuevo.
    assert [(i["guid"], i["status"]) for i in items] == [("g-old", "ignored"), ("g-new", "pending")]
    assert items[1]["post_text"] == "📰 La más reciente\n\nResumen de prueba\n\nhttps://example.com/nueva"
    source = fetch_source(app, source_id)
    assert source["baseline_done"] == 1
    assert source["last_success_at"] == "2026-12-22T12:00:00Z"
    assert source["next_check_at"] == "2026-12-22T12:05:00Z"


def test_create_test_draft_picks_newest_by_date_even_if_feed_is_oldest_first(app, monkeypatch):
    source_id = insert_source(app, baseline_done=0, next_check_at=None)
    body = rss_bytes(
        [
            rss_item("Antigua", "https://example.com/vieja", "g-old", published="Mon, 14 Dec 2026 10:00:00 GMT"),
            rss_item("Reciente", "https://example.com/nueva", "g-new", published="Mon, 21 Dec 2026 10:00:00 GMT"),
            rss_item("Intermedia", "https://example.com/media", "g-mid", published="Thu, 17 Dec 2026 10:00:00 GMT"),
        ]
    )
    _patch_fetch(monkeypatch, _feed_result(body))

    with app.app_context():
        item_id, message, ok = worker.create_test_draft(source_id)

    assert ok and item_id
    pending = fetch_items(app, status="pending")
    assert [p["guid"] for p in pending] == ["g-new"]
    assert {i["guid"] for i in fetch_items(app, status="ignored")} == {"g-old", "g-mid"}


def test_create_test_draft_does_not_duplicate_pending_draft(app, monkeypatch):
    source_id = insert_source(app, baseline_done=1)
    body = rss_bytes([rss_item("La más reciente", "https://example.com/nueva", "g-new")])
    _patch_fetch(monkeypatch, _feed_result(body))

    with app.app_context():
        first_id, _, ok = worker.create_test_draft(source_id)
        second_id, message, ok2 = worker.create_test_draft(source_id)

    assert ok and ok2
    assert first_id == second_id
    assert "ya tiene un borrador" in message
    assert len(fetch_items(app)) == 1


def test_create_test_draft_revives_discarded_or_published_item(app, monkeypatch):
    source_id = insert_source(app, baseline_done=1)
    item_id = insert_item(
        app, source_id, guid="g-new", title="La más reciente", status="discarded", post_text="viejo",
        discarded_at="2026-12-21T10:00:00Z",
    )
    body = rss_bytes([rss_item("La más reciente", "https://example.com/nueva", "g-new")])
    _patch_fetch(monkeypatch, _feed_result(body))

    with app.app_context():
        returned_id, message, ok = worker.create_test_draft(source_id)

    assert ok and returned_id == item_id
    draft = fetch_items(app)[0]
    assert draft["status"] == "pending"
    assert draft["post_text"] == "📰 La más reciente\n\nResumen de prueba\n\nhttps://example.com/nueva"
    assert draft["discarded_at"] is None and draft["published_at_manual"] is None


def test_create_test_draft_handles_errors(app, monkeypatch):
    source_id = insert_source(app, baseline_done=0)
    _patch_fetch(monkeypatch, feeds.FeedError("HTTP 404"))
    with app.app_context():
        item_id, message, ok = worker.create_test_draft(source_id)
    assert (item_id, ok) == (None, False)
    assert "HTTP 404" in message
    assert fetch_source(app, source_id)["baseline_done"] == 0  # no se tocó la línea base

    _patch_fetch(monkeypatch, _feed_result(rss_bytes([])))
    with app.app_context():
        item_id, message, ok = worker.create_test_draft(source_id)
    assert (item_id, ok) == (None, False)
    assert "no contiene entradas" in message

    with app.app_context():
        assert worker.create_test_draft(99999)[2] is False


# ---------------------------------------------------------------------------
# Telegram
# ---------------------------------------------------------------------------


def test_notify_new_drafts_sends_telegram_message_with_intent_button(app, monkeypatch):
    app.config["TELEGRAM_BOT_TOKEN"] = "123:ABC"
    app.config["TELEGRAM_CHAT_ID"] = "999"
    app.config["BASE_URL"] = "https://x-publicar.example.com/"
    calls = []

    class FakeResponse:
        status_code = 200

    def fake_post(url, json=None, timeout=None):
        calls.append({"url": url, "json": json, "timeout": timeout})
        return FakeResponse()

    monkeypatch.setattr(notify.httpx, "post", fake_post)
    items = [
        {"id": 1, "source_name": "Blog", "post_text": "Hola\n\nhttps://example.com/a"},
        {"id": 2, "source_name": "Canal", "post_text": "Vídeo\n\nhttps://example.com/b"},
    ]
    with app.app_context():
        notify.notify_new_drafts(items)

    assert len(calls) == 2
    first = calls[0]
    assert first["url"] == "https://api.telegram.org/bot123:ABC/sendMessage"
    assert first["json"]["chat_id"] == "999"
    assert "Blog" in first["json"]["text"] and "Hola" in first["json"]["text"]
    keyboard = first["json"]["reply_markup"]["inline_keyboard"]
    assert keyboard[0][0]["text"].startswith("Publicar en X")
    assert keyboard[0][0]["url"] == posting.intent_url("Hola\n\nhttps://example.com/a")
    assert keyboard[1][0]["url"] == "https://x-publicar.example.com/"


def test_notify_without_configuration_or_on_network_error_does_nothing(app, monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("No debería llamarse a Telegram sin configuración")

    monkeypatch.setattr(notify.httpx, "post", fail)
    with app.app_context():
        notify.notify_new_drafts([{"source_name": "Blog", "post_text": "Hola"}])
        notify.notify_new_drafts([])

    app.config["TELEGRAM_BOT_TOKEN"] = "123:ABC"
    app.config["TELEGRAM_CHAT_ID"] = "999"

    def broken_post(*args, **kwargs):
        raise notify.httpx.ConnectError("sin red")

    monkeypatch.setattr(notify.httpx, "post", broken_post)
    with app.app_context():
        notify.notify_new_drafts([{"source_name": "Blog", "post_text": "Hola"}])  # no lanza


def test_notify_limits_to_five_messages(app, monkeypatch):
    app.config["TELEGRAM_BOT_TOKEN"] = "123:ABC"
    app.config["TELEGRAM_CHAT_ID"] = "999"
    calls = []

    class FakeResponse:
        status_code = 200

    monkeypatch.setattr(notify.httpx, "post", lambda url, json, timeout: calls.append(json) or FakeResponse())
    items = [{"source_name": "Blog", "post_text": f"Post {n}"} for n in range(8)]
    with app.app_context():
        notify.notify_new_drafts(items)
    assert len(calls) == 5
