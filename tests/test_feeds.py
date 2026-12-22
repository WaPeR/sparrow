from __future__ import annotations

import httpx
import pytest

from publicarx import feeds
from tests.support import CHANNEL_ID, rss_bytes, rss_item


def _mock_client(handler):
    transport = httpx.MockTransport(handler)
    return transport


# ---------------------------------------------------------------------------
# Validación y descarga
# ---------------------------------------------------------------------------


def test_validate_feed_url():
    assert feeds.validate_feed_url(" https://example.com/feed/ ") == "https://example.com/feed/"
    assert feeds.validate_feed_url("http://localhost:8000/rss.xml") == "http://localhost:8000/rss.xml"
    for bad in ("", "   ", "ftp://example.com/feed", "example.com/feed", "https://", "https://ex.com/a b"):
        with pytest.raises(ValueError):
            feeds.validate_feed_url(bad)


def test_validate_http_url():
    assert feeds.validate_http_url("https://i.ytimg.com/vi/x/hq.jpg") == "https://i.ytimg.com/vi/x/hq.jpg"
    assert feeds.validate_http_url("http://example.com/x.png") == "http://example.com/x.png"
    assert feeds.validate_http_url("javascript:alert(1)") == ""
    assert feeds.validate_http_url("data:image/png;base64,AAAA") == ""
    assert feeds.validate_http_url("") == ""
    assert feeds.validate_http_url("https://example.com/" + "a" * 2100) == ""


def test_fetch_feed_ok_returns_body_and_validators():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["ua"] = request.headers.get("user-agent")
        seen["accept"] = request.headers.get("accept")
        assert "if-none-match" not in request.headers
        return httpx.Response(
            200,
            content=b"<rss><channel></channel></rss>",
            headers={"ETag": '"v1"', "Last-Modified": "Mon, 21 Dec 2026 10:00:00 GMT"},
        )

    result = feeds.fetch_feed(
        "https://example.com/feed.xml", timeout=5.0, max_bytes=1024, transport=_mock_client(handler)
    )
    assert result.not_modified is False
    assert result.body == b"<rss><channel></channel></rss>"
    assert result.etag == '"v1"'
    assert result.last_modified == "Mon, 21 Dec 2026 10:00:00 GMT"
    assert seen["url"] == "https://example.com/feed.xml"
    assert seen["ua"] == feeds.USER_AGENT
    assert "application/rss+xml" in seen["accept"]


def test_fetch_feed_sends_conditional_headers_and_handles_304():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["if-none-match"] == '"v1"'
        assert request.headers["if-modified-since"] == "Mon, 21 Dec 2026 10:00:00 GMT"
        return httpx.Response(304)

    result = feeds.fetch_feed(
        "https://example.com/feed.xml",
        etag='"v1"',
        last_modified="Mon, 21 Dec 2026 10:00:00 GMT",
        timeout=5.0,
        transport=_mock_client(handler),
    )
    assert result.not_modified is True
    assert result.body == b""
    assert result.etag == '"v1"'
    assert result.last_modified == "Mon, 21 Dec 2026 10:00:00 GMT"


def test_fetch_feed_304_without_validators_keeps_none():
    result = feeds.fetch_feed(
        "https://example.com/feed.xml",
        etag='"v1"',
        timeout=5.0,
        transport=_mock_client(lambda request: httpx.Response(304)),
    )
    assert result.not_modified is True
    assert result.etag == '"v1"'
    assert result.last_modified is None


def test_fetch_feed_http_error_becomes_feed_error():
    with pytest.raises(feeds.FeedError, match="HTTP 404"):
        feeds.fetch_feed(
            "https://example.com/feed.xml",
            timeout=5.0,
            transport=_mock_client(lambda request: httpx.Response(404, text="nope")),
        )


def test_fetch_feed_empty_body_is_error():
    with pytest.raises(feeds.FeedError, match="vacía"):
        feeds.fetch_feed(
            "https://example.com/feed.xml",
            timeout=5.0,
            transport=_mock_client(lambda request: httpx.Response(200, content=b"   \n")),
        )


def test_fetch_feed_rejects_too_large_body():
    body = b"x" * 500

    with pytest.raises(feeds.FeedError, match="tamaño máximo"):
        feeds.fetch_feed(
            "https://example.com/feed.xml",
            timeout=5.0,
            max_bytes=100,
            transport=_mock_client(lambda request: httpx.Response(200, content=body)),
        )


def test_fetch_feed_rejects_too_large_declared_content_length():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=iter([b"x" * 50]),
            headers={"Content-Length": "999999"},
        )

    with pytest.raises(feeds.FeedError, match="tamaño máximo"):
        feeds.fetch_feed(
            "https://example.com/feed.xml", timeout=5.0, max_bytes=100, transport=_mock_client(handler)
        )


def test_fetch_feed_timeout_and_connect_errors_become_feed_error():
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("tardó demasiado", request=request)

    with pytest.raises(feeds.FeedError, match="Tiempo de espera"):
        feeds.fetch_feed("https://example.com/feed.xml", timeout=0.1, transport=_mock_client(timeout_handler))

    def connect_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("sin red", request=request)

    with pytest.raises(feeds.FeedError, match="No se pudo conectar"):
        feeds.fetch_feed("https://example.com/feed.xml", timeout=0.1, transport=_mock_client(connect_handler))


def test_fetch_feed_retries_transient_5xx(monkeypatch):
    monkeypatch.setattr(feeds, "RETRY_DELAY_SECONDS", 0)
    attempts = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        if len(attempts) < 3:
            return httpx.Response(503, text="no disponible")
        return httpx.Response(200, content=b"<rss version='2.0'><channel></channel></rss>")

    result = feeds.fetch_feed(
        feeds.YOUTUBE_FEED_URL + "?channel_id=" + CHANNEL_ID,
        timeout=5.0,
        transport=httpx.MockTransport(handler),
    )
    assert len(attempts) == 3
    assert result.body.startswith(b"<rss")


def test_fetch_feed_gives_up_after_retries(monkeypatch):
    monkeypatch.setattr(feeds, "RETRY_DELAY_SECONDS", 0)
    attempts = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        return httpx.Response(503, text="no disponible")

    with pytest.raises(feeds.FeedError, match="HTTP 503"):
        feeds.fetch_feed(
            feeds.YOUTUBE_FEED_URL + "?channel_id=" + CHANNEL_ID,
            timeout=5.0,
            transport=httpx.MockTransport(handler),
        )
    assert len(attempts) == feeds.RETRY_ATTEMPTS


def test_fetch_feed_does_not_retry_404():
    attempts = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        return httpx.Response(404, text="no")

    with pytest.raises(feeds.FeedError, match="HTTP 404"):
        feeds.fetch_feed("https://example.com/feed.xml", timeout=5.0, transport=httpx.MockTransport(handler))
    assert len(attempts) == 1


# ---------------------------------------------------------------------------
# RSS / Atom
# ---------------------------------------------------------------------------


def test_parse_entries_rss_and_invalid_content():
    body = rss_bytes([rss_item("Hola", "https://example.com/hola", "g-1")])
    entries = feeds.parse_entries(body)
    assert len(entries) == 1
    assert entries[0].title == "Hola"

    with pytest.raises(feeds.FeedError, match="no parece un feed"):
        feeds.parse_entries(b"<html><body>Esto no es un feed</body></html>")


def test_parse_entries_empty_valid_feed_is_not_error():
    assert feeds.parse_entries(rss_bytes([])) == []


def test_entry_to_item_rss_basic_and_html_cleanup():
    body = rss_bytes(
        [
            rss_item(
                "Título &amp; <b>bonito</b>",
                "https://example.com/post-1",
                "guid-1",
                description="<p>Resumen <strong>con HTML</strong></p><script>malo()</script>",
                published="Sun, 20 Dec 2026 09:30:00 GMT",
            )
        ]
    )
    entry = feeds.parse_entries(body)[0]
    item = feeds.entry_to_item(entry)
    assert item["guid"] == "guid-1"
    assert item["title"] == "Título & bonito"
    assert item["link"] == "https://example.com/post-1"
    assert item["summary"] == "Resumen con HTML"
    assert item["published_at"] == "2026-12-20T09:30:00Z"
    assert item["image_url"] is None


def test_entry_to_item_images_from_rss():
    extra_thumb = (
        '<media:thumbnail xmlns:media="http://search.yahoo.com/mrss/" '
        'url="https://example.com/thumb.jpg" />'
    )
    body = rss_bytes([rss_item("Con miniatura", "https://example.com/a", "g-a", extra=extra_thumb)])
    item = feeds.entry_to_item(feeds.parse_entries(body)[0])
    assert item["image_url"] == "https://example.com/thumb.jpg"

    enclosure = '<enclosure url="https://example.com/foto.png" type="image/png" length="123" />'
    body = rss_bytes([rss_item("Con enclosure", "https://example.com/b", "g-b", extra=enclosure)])
    assert feeds.entry_to_item(feeds.parse_entries(body)[0])["image_url"] == "https://example.com/foto.png"

    body = rss_bytes(
        [rss_item("Con img", "https://example.com/c", "g-c", description='<p>x</p><img src="https://example.com/inline.jpg" alt="x">')]
    )
    assert feeds.entry_to_item(feeds.parse_entries(body)[0])["image_url"] == "https://example.com/inline.jpg"

    # Un enlace peligroso nunca se guarda como imagen.
    body = rss_bytes(
        [rss_item("Img mala", "https://example.com/d", "g-d", description='<img src="javascript:alert(1)">')]
    )
    assert feeds.entry_to_item(feeds.parse_entries(body)[0])["image_url"] is None


def test_entry_to_item_guid_fallbacks_and_missing_title():
    entry = feeds.parse_entries(rss_bytes([rss_item("", "https://example.com/sin-titulo", "")]))[0]
    # Sin guid, feedparser usa el enlace como id.
    item = feeds.entry_to_item(entry)
    assert item["guid"] == "https://example.com/sin-titulo"
    assert item["title"] == "https://example.com/sin-titulo"

    # Sin título ni enlace no hay nada publicable.
    empty = feeds.parse_entries(rss_bytes([rss_item("", "", "solo-guid")]))[0]
    assert feeds.entry_to_item(empty) is None

    # Sin id ni enlace, se genera un guid estable con título + fecha.
    no_ids = feeds.parse_entries(
        b"<rss version='2.0'><channel><item><title>Solo titulo</title>"
        b"<pubDate>Mon, 21 Dec 2026 08:00:00 GMT</pubDate></item></channel></rss>"
    )[0]
    generated = feeds.entry_to_item(no_ids)
    assert generated["guid"].startswith("sha1:")
    assert generated["published_at"] == "2026-12-21T08:00:00Z"


def test_entry_to_item_atom_link_and_updated_date():
    atom = b"""<?xml version="1.0" encoding="utf-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <title>Blog Atom</title>
      <id>urn:uuid:60a76c80</id>
      <updated>2026-12-21T10:00:00Z</updated>
      <entry>
        <title>Entrada Atom</title>
        <link rel="alternate" type="text/html" href="https://example.com/atom-1"/>
        <id>urn:uuid:entrada-1</id>
        <updated>2026-12-21T09:00:00Z</updated>
        <author><name>Ana</name></author>
        <summary type="html">&lt;p&gt;Resumen &lt;em&gt;Atom&lt;/em&gt;&lt;/p&gt;</summary>
      </entry>
    </feed>"""
    item = feeds.entry_to_item(feeds.parse_entries(atom)[0])
    assert item["guid"] == "urn:uuid:entrada-1"
    assert item["title"] == "Entrada Atom"
    assert item["link"] == "https://example.com/atom-1"
    assert item["summary"] == "Resumen Atom"
    assert item["author"] == "Ana"
    assert item["published_at"] == "2026-12-21T09:00:00Z"


def test_entry_to_item_long_fields_are_truncated():
    long_title = "T" * 1500
    body = rss_bytes([rss_item(long_title, "https://example.com/largo", "g-largo", description="S" * 1000)])
    item = feeds.entry_to_item(feeds.parse_entries(body)[0])
    assert len(item["title"]) == 1000
    assert len(item["summary"]) == 600


# ---------------------------------------------------------------------------
# YouTube
# ---------------------------------------------------------------------------


def _yt_feed(*entries: str) -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" '
        'xmlns:media="http://search.yahoo.com/mrss/" xmlns="http://www.w3.org/2005/Atom">'
        f'<link rel="self" href="http://www.youtube.com/feeds/videos.xml?channel_id={CHANNEL_ID}"/>'
        f"<id>yt:channel:{CHANNEL_ID}</id>"
        f"<yt:channelId>{CHANNEL_ID}</yt:channelId>"
        "<title>Canal de prueba</title>"
        f'<link rel="alternate" href="https://www.youtube.com/channel/{CHANNEL_ID}"/>'
        "<author><name>Autora del canal</name><uri>https://www.youtube.com/channel/x</uri></author>"
        + "".join(entries)
        + "</feed>"
    ).encode("utf-8")


def _yt_entry(
    video_id: str,
    title: str,
    *,
    published: str = "2026-12-20T15:00:00+00:00",
    description: str = "Descripción del vídeo.",
    thumbnail: str | None = None,
) -> str:
    if thumbnail is None:
        thumbnail = f"https://i4.ytimg.com/vi/{video_id}/hqdefault.jpg"
    thumb_el = f'<media:thumbnail url="{thumbnail}" width="480" height="360"/>' if thumbnail else ""
    return (
        "<entry>"
        f"<id>yt:video:{video_id}</id>"
        f"<yt:videoId>{video_id}</yt:videoId>"
        f"<yt:channelId>{CHANNEL_ID}</yt:channelId>"
        f"<title>{title}</title>"
        f'<link rel="alternate" href="https://www.youtube.com/watch?v={video_id}"/>'
        "<author><name>Autora del canal</name><uri>https://www.youtube.com/channel/x</uri></author>"
        f"<published>{published}</published>"
        f"<updated>{published}</updated>"
        "<media:group>"
        f"<media:title>{title}</media:title>"
        f'<media:content url="https://www.youtube.com/v/{video_id}?version=3" type="application/x-shockwave-flash" width="640" height="390"/>'
        f"{thumb_el}"
        f"<media:description>{description}</media:description>"
        "</media:group>"
        "</entry>"
    )


def test_parse_youtube_feed_entries():
    body = _yt_feed(_yt_entry("abc123XYZ_-", "Vídeo de prueba"))
    entries = feeds.parse_entries(body)
    assert len(entries) == 1
    item = feeds.entry_to_item(entries[0])
    assert item["guid"] == "yt:video:abc123XYZ_-"
    assert item["title"] == "Vídeo de prueba"
    assert item["link"] == "https://www.youtube.com/watch?v=abc123XYZ_-"
    assert item["summary"] == "Descripción del vídeo."
    assert item["author"] == "Autora del canal"
    assert item["image_url"] == "https://i4.ytimg.com/vi/abc123XYZ_-/hqdefault.jpg"
    assert item["published_at"] == "2026-12-20T15:00:00Z"


def test_parse_youtube_feed_short_without_title_falls_back_to_link():
    body = _yt_feed(_yt_entry("short000001", ""))
    item = feeds.entry_to_item(feeds.parse_entries(body)[0])
    # En YouTube el enlace es más útil que el id si faltara el título.
    assert item["title"] == "https://www.youtube.com/watch?v=short000001"
    assert item["link"] == "https://www.youtube.com/watch?v=short000001"


def test_parse_youtube_input_variants():
    assert feeds.parse_youtube_input(CHANNEL_ID) == ("channel_id", CHANNEL_ID)
    assert feeds.parse_youtube_input(f"https://www.youtube.com/channel/{CHANNEL_ID}") == ("channel_id", CHANNEL_ID)
    assert feeds.parse_youtube_input(f"https://youtube.com/channel/{CHANNEL_ID}/featured") == ("channel_id", CHANNEL_ID)
    assert feeds.parse_youtube_input("@mi_canal") == ("handle", "mi_canal")
    assert feeds.parse_youtube_input("@mi.canal") == ("handle", "mi.canal")
    assert feeds.parse_youtube_input("https://www.youtube.com/@mi-canal/videos") == ("handle", "mi-canal")
    assert feeds.parse_youtube_input("youtube.com/@micanal") == ("handle", "micanal")
    assert feeds.parse_youtube_input("micanal") == ("handle", "micanal")


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "   ",
        "@",
        "@ab",
        "@handle con espacios",
        "https://vimeo.com/canal",
        "https://www.youtube.com/watch?v=abc",
        "https://www.youtube.com/c/canalpersonalizado",
        "https://www.youtube.com/feed/channels",
        "https://www.youtube.com/@ab",
    ],
)
def test_parse_youtube_input_rejects_invalid(bad):
    with pytest.raises(ValueError):
        feeds.parse_youtube_input(bad)


def test_extract_channel_id_from_html_patterns():
    assert feeds.extract_channel_id_from_html(f'<link rel="alternate" href="https://www.youtube.com/feeds/videos.xml?channel_id={CHANNEL_ID}">') == CHANNEL_ID
    assert feeds.extract_channel_id_from_html('{"channelId":"%s"}' % CHANNEL_ID) == CHANNEL_ID
    assert feeds.extract_channel_id_from_html('var x = {"externalId":"%s"};' % CHANNEL_ID) == CHANNEL_ID
    assert feeds.extract_channel_id_from_html(f'href="/channel/{CHANNEL_ID}"') == CHANNEL_ID
    assert feeds.extract_channel_id_from_html(
        f'<meta property="og:url" content="https://www.youtube.com/channel/{CHANNEL_ID}">'
    ) == CHANNEL_ID
    assert feeds.extract_channel_id_from_html("<html>sin nada</html>") is None
    assert feeds.extract_channel_id_from_html("UCdemasiadocorto") is None


def test_extract_channel_id_ignores_recommended_channels():
    recommended = "UC" + "z" * 22
    # La página real incluye antes los canales recomendados; manda el externalId.
    html = (
        f'<script>var x={{"channelId":"{recommended}"}};</script>'
        f'<script>var y={{"externalId":"{CHANNEL_ID}"}};</script>'
        f'<script>var z={{"channelId":"{recommended}"}};</script>'
    )
    assert feeds.extract_channel_id_from_html(html) == CHANNEL_ID

    # Si solo hay channelId y es único, se acepta; si hay varios, no se adivina.
    assert feeds.extract_channel_id_from_html(f'{{"channelId":"{CHANNEL_ID}"}}') == CHANNEL_ID
    assert feeds.extract_channel_id_from_html(f'{{"channelId":"{CHANNEL_ID}","channelId":"{recommended}"}}') is None

    # Enlace RSS con atributos en otro orden.
    rss_first = f'<link href="https://www.youtube.com/feeds/videos.xml?channel_id={CHANNEL_ID}" rel="alternate" type="application/rss+xml">'
    assert feeds.extract_channel_id_from_html(rss_first) == CHANNEL_ID


def test_resolve_youtube_input_without_network_for_channel_id():
    assert feeds.resolve_youtube_input(f"https://www.youtube.com/channel/{CHANNEL_ID}") == CHANNEL_ID


def test_resolve_handle_to_channel_id_reads_public_page():
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://www.youtube.com/@micanal"
        assert "Mozilla" in request.headers.get("user-agent", "")
        assert "en-US" in request.headers.get("accept-language", "")
        assert "SOCS=CAI" in request.headers.get("cookie", "")
        return httpx.Response(
            200,
            html=f'<html><head><link rel="alternate" type="application/rss+xml" title="RSS" href="https://www.youtube.com/feeds/videos.xml?channel_id={CHANNEL_ID}"></head></html>',
        )

    channel_id = feeds.resolve_handle_to_channel_id("micanal", transport=httpx.MockTransport(handler))
    assert channel_id == CHANNEL_ID


def test_resolve_handle_to_channel_id_errors():
    def not_found(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, text="no")

    with pytest.raises(feeds.FeedError, match="HTTP 404"):
        feeds.resolve_handle_to_channel_id("noexiste", transport=httpx.MockTransport(not_found))

    def no_id(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>otra cosa</html>")

    with pytest.raises(feeds.FeedError, match="No se encontró el ID"):
        feeds.resolve_handle_to_channel_id("raro", transport=httpx.MockTransport(no_id))

    def broken(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("sin red", request=request)

    with pytest.raises(feeds.FeedError, match="No se pudo conectar"):
        feeds.resolve_handle_to_channel_id("raro", transport=httpx.MockTransport(broken))


def test_youtube_feed_url_with_and_without_shorts():
    assert feeds.youtube_feed_url(CHANNEL_ID) == feeds.YOUTUBE_FEED_URL + "?channel_id=" + CHANNEL_ID
    assert feeds.youtube_feed_url(CHANNEL_ID, include_shorts=True) == (
        feeds.YOUTUBE_FEED_URL + "?channel_id=" + CHANNEL_ID
    )
    assert feeds.youtube_feed_url(CHANNEL_ID, include_shorts=False) == (
        feeds.YOUTUBE_FEED_URL + "?playlist_id=UULF" + CHANNEL_ID[2:]
    )
    with pytest.raises(ValueError):
        feeds.youtube_feed_url("UCdemasiadocorto")
