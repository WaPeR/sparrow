"""Lectura de feeds RSS/Atom y del feed público de YouTube (sin API key)."""
from __future__ import annotations

import calendar
import hashlib
import html as html_lib
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlsplit

import feedparser
import httpx

from .i18n import t
from .posting import clean_text
from .timeutil import to_iso

USER_AGENT = "Sparrow/1.0 (RSS/Atom reader; assisted publishing on X)"
YOUTUBE_FEED_URL = "https://www.youtube.com/feeds/videos.xml"
BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/126.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9,es;q=0.8",
}
# Cookie de consentimiento que evita la redirección a consent.youtube.com.
YOUTUBE_COOKIES = {"SOCS": "CAI"}

CHANNEL_ID_RE = re.compile(r"^UC[A-Za-z0-9_-]{22}$")
HANDLE_RE = re.compile(r"^[A-Za-z0-9._-]{3,100}$")

# YouTube (y otros servidores) devuelven a veces 503/429 pasajeros: se reintenta.
RETRY_STATUSES = {429, 500, 502, 503, 504}
RETRY_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 0.8


class FeedError(Exception):
    """No se pudo obtener o interpretar el feed."""


@dataclass
class FetchResult:
    not_modified: bool = False
    body: bytes = b""
    etag: str | None = None
    last_modified: str | None = None


def validate_feed_url(raw: str) -> str:
    value = (raw or "").strip()
    if not value:
        raise ValueError(t("Indica la URL del feed."))
    if len(value) > 2000:
        raise ValueError(t("La URL del feed es demasiado larga."))
    if any(ch.isspace() for ch in value):
        raise ValueError(t("La URL del feed no puede contener espacios."))
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ValueError(t("La URL del feed debe empezar por http:// o https://."))
    return value


def validate_http_url(raw: str, *, max_len: int = 2000) -> str:
    value = (raw or "").strip()
    if not value or len(value) > max_len:
        return ""
    try:
        parts = urlsplit(value)
    except ValueError:
        return ""
    if parts.scheme in ("http", "https") and parts.netloc:
        return value
    return ""


def fetch_feed(
    url: str,
    *,
    etag: str | None = None,
    last_modified: str | None = None,
    timeout: float = 20.0,
    max_bytes: int = 2 * 1024 * 1024,
    transport: httpx.BaseTransport | None = None,
) -> FetchResult:
    """Descarga un feed con petición condicional y límite de tamaño."""
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": (
            "application/rss+xml, application/atom+xml, application/xml;q=0.9, "
            "text/xml;q=0.8, */*;q=0.1"
        ),
    }
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified

    limit_mb = max_bytes / (1024 * 1024)
    too_big = t("El feed supera el tamaño máximo permitido ({mb} MB).", mb=f"{limit_mb:g}")
    last_retry_error = ""
    try:
        for attempt in range(RETRY_ATTEMPTS):
            with httpx.Client(
                follow_redirects=True, timeout=timeout, headers=headers, transport=transport
            ) as client:
                with client.stream("GET", url) as response:
                    status = response.status_code
                    if status == 304:
                        return FetchResult(
                            not_modified=True,
                            etag=response.headers.get("etag") or etag,
                            last_modified=response.headers.get("last-modified")
                            or last_modified,
                        )
                    if status in RETRY_STATUSES and attempt + 1 < RETRY_ATTEMPTS:
                        last_retry_error = t(
                            "El servidor respondió HTTP {status}.", status=status
                        )
                    elif status >= 300:
                        raise FeedError(
                            t("El servidor respondió HTTP {status}.", status=status)
                        )
                    else:
                        declared = response.headers.get("content-length")
                        if declared:
                            try:
                                if int(declared) > max_bytes:
                                    raise FeedError(too_big)
                            except ValueError:
                                pass
                        chunks: list[bytes] = []
                        size = 0
                        for chunk in response.iter_bytes():
                            size += len(chunk)
                            if size > max_bytes:
                                raise FeedError(too_big)
                            chunks.append(chunk)
                        body = b"".join(chunks)
                        if not body.strip():
                            raise FeedError(t("El servidor devolvió una respuesta vacía."))
                        return FetchResult(
                            body=body,
                            etag=response.headers.get("etag"),
                            last_modified=response.headers.get("last-modified"),
                        )
            # Solo se llega aquí tras una respuesta 5xx/429 reintentable.
            time.sleep(RETRY_DELAY_SECONDS * (attempt + 1))
    except FeedError:
        raise
    except httpx.TimeoutException as exc:
        raise FeedError(t("Tiempo de espera agotado al contactar con el feed.")) from exc
    except httpx.RequestError as exc:
        raise FeedError(t("No se pudo conectar con el feed: {error}", error=exc)) from exc
    raise FeedError(last_retry_error or t("El servidor no devolvió una respuesta válida."))


def parse_entries(body: bytes) -> list:
    """Interpreta RSS/Atom y devuelve las entradas (lista vacía si el feed es válido pero no tiene)."""
    parsed = feedparser.parse(body)
    entries = list(parsed.entries or [])
    if not entries and (parsed.bozo or not parsed.get("version")):
        exc = getattr(parsed, "bozo_exception", None)
        detail = f" ({str(exc)[:120]})" if exc else ""
        raise FeedError(
            t("El contenido no parece un feed RSS o Atom válido{detail}.", detail=detail)
        )
    return entries


def entry_datetime(entry) -> datetime | None:
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        value = entry.get(key)
        if value:
            try:
                return datetime.fromtimestamp(calendar.timegm(value), tz=timezone.utc)
            except (OverflowError, ValueError, TypeError):
                pass
    return None


def extract_image(entry) -> str | None:
    for thumb in entry.get("media_thumbnail") or []:
        if isinstance(thumb, dict) and thumb.get("url"):
            url = validate_http_url(str(thumb["url"]))
            if url:
                return url
    for media in entry.get("media_content") or []:
        if not isinstance(media, dict):
            continue
        medium = str(media.get("medium") or "")
        mime = str(media.get("type") or "")
        if media.get("url") and (medium == "image" or mime.startswith("image/")):
            url = validate_http_url(str(media["url"]))
            if url:
                return url
    for enclosure in entry.get("enclosures") or []:
        if isinstance(enclosure, dict) and str(enclosure.get("type") or "").startswith("image/"):
            url = validate_http_url(str(enclosure.get("href") or enclosure.get("url") or ""))
            if url:
                return url
    html = entry.get("summary") or ""
    if not html and entry.get("content"):
        content = entry.get("content")
        if isinstance(content, list) and content and isinstance(content[0], dict):
            html = content[0].get("value", "")
    match = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', str(html), re.IGNORECASE)
    if match:
        return validate_http_url(html_lib.unescape(match.group(1))) or None
    return None


def entry_to_item(entry) -> dict | None:
    """Convierte una entrada de feedparser en un diccionario listo para la base de datos."""
    link = str(entry.get("link") or "").strip()
    if not link:
        for candidate in entry.get("links") or []:
            if isinstance(candidate, dict) and candidate.get("rel") == "alternate" and candidate.get("href"):
                link = str(candidate["href"]).strip()
                break
    if not link and entry.get("href"):
        link = str(entry["href"]).strip()
    link = link[:2000]

    title = clean_text(entry.get("title") or "", max_len=1000)
    if not title:
        if not link:
            return None
        title = link

    raw_summary = (
        entry.get("media_description")
        or entry.get("summary")
        or entry.get("description")
        or ""
    )
    summary = clean_text(raw_summary, max_len=600)
    author = clean_text(entry.get("author") or "", max_len=200)

    guid = str(entry.get("id") or entry.get("guid") or "").strip()
    if not guid:
        guid = link
    if not guid:
        published_raw = str(entry.get("published") or entry.get("updated") or "")
        guid = "sha1:" + hashlib.sha1((title + "|" + published_raw).encode("utf-8")).hexdigest()
    guid = guid[:1000]

    published = entry_datetime(entry)
    return {
        "guid": guid,
        "title": title,
        "link": link,
        "summary": summary,
        "author": author,
        "image_url": extract_image(entry),
        "published_at": to_iso(published) if published else None,
    }


# ---------------------------------------------------------------------------
# YouTube (feed público, sin API key)
# ---------------------------------------------------------------------------


def parse_youtube_input(raw: str) -> tuple[str, str]:
    """Devuelve ('channel_id', 'UC…') o ('handle', 'nombre') a partir de lo que pegue el usuario."""
    value = (raw or "").strip()
    if not value:
        raise ValueError(t("Indica el canal de YouTube (@handle, URL o ID UC…)."))
    if CHANNEL_ID_RE.match(value):
        return ("channel_id", value)
    match = re.search(r"youtube\.com/channel/(UC[A-Za-z0-9_-]{22})", value, re.IGNORECASE)
    if match:
        return ("channel_id", match.group(1))
    match = re.search(r"youtube\.com/@([A-Za-z0-9._-]{3,100})", value, re.IGNORECASE)
    if match:
        return ("handle", match.group(1))
    if value.startswith("@"):
        handle = value[1:].strip("/")
        if HANDLE_RE.match(handle):
            return ("handle", handle)
        raise ValueError(t("El @handle de YouTube no parece válido."))
    if "/" in value or "." in value or ":" in value:
        raise ValueError(
            t(
                "URL de YouTube no reconocida. Usa https://youtube.com/@tu-canal, "
                "https://youtube.com/channel/UC… o el @handle."
            )
        )
    if HANDLE_RE.match(value):
        return ("handle", value)
    raise ValueError(t("No se reconoce el canal. Usa el @handle, la URL del canal o su ID UC…."))


def extract_channel_id_from_html(html_text: str) -> str | None:
    """Extrae el ID del canal propio de la página pública de YouTube.

    La página incluye IDs de canales recomendados, así que se priorizan las
    fuentes que identifican al canal dueño de la página (enlace RSS, externalId,
    URL canónica) y solo se usa ``channelId`` si aparece una única vez.
    """
    text = str(html_text or "")
    # 1) Etiquetas <link> (órdenes de atributos variables).
    for tag in re.findall(r"<link\b[^>]*>", text, flags=re.IGNORECASE):
        lower = tag.lower()
        if "rss+xml" in lower:
            match = re.search(r"channel_id=(UC[A-Za-z0-9_-]{22})", tag)
            if match:
                return match.group(1)
        if 'rel="canonical"' in lower:
            match = re.search(r"/channel/(UC[A-Za-z0-9_-]{22})", tag)
            if match:
                return match.group(1)
    # 2) Datos de la página del propio canal.
    patterns = (
        r'"externalId"\s*:\s*"(UC[A-Za-z0-9_-]{22})"',
        r'<meta[^>]+property="og:url"[^>]+content="https://www\.youtube\.com/channel/(UC[A-Za-z0-9_-]{22})"',
        r"channel_id=(UC[A-Za-z0-9_-]{22})",
        r"/channel/(UC[A-Za-z0-9_-]{22})",
    )
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1)
    # 3) Último recurso: un único channelId en toda la página.
    ids = set(re.findall(r'"channelId"\s*:\s*"(UC[A-Za-z0-9_-]{22})"', text))
    if len(ids) == 1:
        return ids.pop()
    return None


def resolve_handle_to_channel_id(
    handle: str, *, transport: httpx.BaseTransport | None = None
) -> str:
    """Resuelve @handle → UC… leyendo la página pública del canal (sin API)."""
    url = f"https://www.youtube.com/@{handle}"
    try:
        with httpx.Client(
            follow_redirects=True,
            timeout=20.0,
            headers=BROWSER_HEADERS,
            cookies=YOUTUBE_COOKIES,
            transport=transport,
        ) as client:
            response = client.get(url)
            response.raise_for_status()
            if "consent.youtube.com" in str(response.url):
                raise FeedError(
                    t("YouTube redirigió a la página de consentimiento; no se pudo leer el canal.")
                )
            page = response.text
    except httpx.HTTPStatusError as exc:
        raise FeedError(
            t(
                "YouTube respondió HTTP {status} al buscar el canal @{handle}.",
                status=exc.response.status_code,
                handle=handle,
            )
        ) from exc
    except httpx.RequestError as exc:
        raise FeedError(
            t(
                "No se pudo conectar con YouTube para resolver @{handle}: {error}",
                handle=handle,
                error=exc,
            )
        ) from exc
    channel_id = extract_channel_id_from_html(page)
    if not channel_id:
        raise FeedError(
            t(
                "No se encontró el ID del canal para @{handle}. Prueba a pegar la URL "
                "con /channel/UC… o el ID que empieza por UC.",
                handle=handle,
            )
        )
    return channel_id


def resolve_youtube_input(raw: str) -> str:
    kind, value = parse_youtube_input(raw)
    if kind == "channel_id":
        return value
    return resolve_handle_to_channel_id(value)


def youtube_feed_url(channel_id: str, *, include_shorts: bool = True) -> str:
    if not CHANNEL_ID_RE.match(channel_id or ""):
        raise ValueError(t("El ID del canal de YouTube no es válido."))
    if include_shorts:
        return f"{YOUTUBE_FEED_URL}?channel_id={channel_id}"
    # El feed "Videos" de YouTube sustituye UC… por UULF… y excluye Shorts.
    return f"{YOUTUBE_FEED_URL}?playlist_id=UULF{channel_id[2:]}"
