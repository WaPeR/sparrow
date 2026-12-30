"""Composición de textos para X: plantillas, recorte y enlace al compositor oficial.

No se usa la API de X. El enlace generado abre el compositor web de X con el texto
prerrellenado para que la persona pulse «Publicar» en su propia sesión.
"""
from __future__ import annotations

import re
import string
from html.parser import HTMLParser
from urllib.parse import quote

from .i18n import t

X_LIMIT = 280
URL_WEIGHT = 23  # X acorta cualquier enlace con t.co y lo cuenta como 23 caracteres

ALLOWED_FIELDS = ("title", "link", "summary", "author", "published", "source")
DEFAULT_TEMPLATES = {
    "rss": "📰 {title}\n\n{summary}\n\n{link}",
    "youtube": "🎬 {title}\n\n{summary}\n\n{link}",
}
PLACEHOLDERS_HELP = ", ".join("{" + field + "}" for field in ALLOWED_FIELDS)

URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
URL_TRAILING = ".,;:!?)]}…'\""


class TemplateError(ValueError):
    """La plantilla no es válida."""


class PostTooLong(ValueError):
    """El texto supera el límite de X."""


def x_length(text: str) -> int:
    """Longitud estimada según las reglas de X (enlaces = 23; CJK/emoji = 2)."""
    total = 0
    pos = 0
    for match in URL_RE.finditer(text):
        raw_url = match.group(0)
        stripped = raw_url.rstrip(URL_TRAILING)
        start = match.start()
        if not stripped:
            continue
        prefix = text[pos:start]
        total += _plain_weight(prefix) + URL_WEIGHT
        consumed_until = start + len(stripped)
        remainder = text[consumed_until:match.end()]
        if remainder:
            total += _plain_weight(remainder)
        pos = match.end()
    total += _plain_weight(text[pos:])
    return total


def _plain_weight(text: str) -> int:
    return sum(_char_weight(ch) for ch in text)


def _char_weight(ch: str) -> int:
    cp = ord(ch)
    if cp in (0x200D, 0xFE0E, 0xFE0F) or 0x1F3FB <= cp <= 0x1F3FF:
        return 0
    if (
        0x1100 <= cp <= 0x11FF  # Hangul Jamo
        or 0x2E80 <= cp <= 0xA4CF  # CJK, Hiragana, Katakana, Hangul compatibility
        or 0xAC00 <= cp <= 0xD7A3  # sílabas Hangul
        or 0xF900 <= cp <= 0xFAFF  # ideogramas de compatibilidad
        or 0xFE30 <= cp <= 0xFE4F
        or 0xFF00 <= cp <= 0xFF60
        or 0xFFE0 <= cp <= 0xFFE6
        or 0x20000 <= cp <= 0x3FFFD
        or 0x1F000 <= cp <= 0x1FAFF  # emoji y símbolos
        or 0x2600 <= cp <= 0x27BF
        or 0x1F1E6 <= cp <= 0x1F1FF
    ):
        return 2
    return 1


class _TextExtractor(HTMLParser):
    BLOCKS = {
        "br", "p", "div", "li", "ul", "ol", "tr", "td", "th", "h1", "h2", "h3",
        "h4", "h5", "h6", "blockquote", "pre", "hr", "section", "article", "table",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in ("script", "style"):
            self._skip += 1
        elif tag in self.BLOCKS:
            self.parts.append(" ")

    def handle_startendtag(self, tag, attrs):
        if tag.lower() in self.BLOCKS:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
        elif tag in self.BLOCKS:
            self.parts.append(" ")

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def clean_text(value, max_len: int | None = None) -> str:
    """Quita HTML, desescapa entidades y normaliza espacios."""
    if value is None:
        return ""
    text = str(value)
    if not text:
        return ""
    try:
        parser = _TextExtractor()
        parser.feed(text)
        parser.close()
        text = "".join(parser.parts)
    except Exception:  # pragma: no cover - HTML extremadamente roto
        text = re.sub(r"<[^>]+>", " ", text)
    text = text.replace("\u00a0", " ").replace("\u200b", "")
    text = re.sub(r"\s+", " ", text).strip()
    if max_len is not None and len(text) > max_len:
        if max_len <= 1:
            text = text[:max_len]
        else:
            text = text[: max_len - 1].rstrip() + "…"
    return text


def validate_template(template: str) -> str:
    """Valida una plantilla y devuelve el texto normalizado."""
    if template is None:
        raise TemplateError(t("La plantilla no puede estar vacía."))
    template = str(template).replace("\r\n", "\n").replace("\r", "\n").strip()
    if not template:
        raise TemplateError(t("La plantilla no puede estar vacía."))
    if len(template) > 1000:
        raise TemplateError(t("La plantilla es demasiado larga (máximo 1000 caracteres)."))
    try:
        pieces = list(string.Formatter().parse(template))
    except ValueError as exc:
        raise TemplateError(
            t("La plantilla no es válida: revisa las llaves «{» y «}».")
        ) from exc
    for _literal, field_name, format_spec, conversion in pieces:
        if field_name is None:
            continue
        if field_name == "" or field_name.isdigit():
            raise TemplateError(
                t("No se admiten posiciones vacías ni numeradas; usa los campos con nombre:")
                + " "
                + PLACEHOLDERS_HELP
                + "."
            )
        if field_name not in ALLOWED_FIELDS:
            raise TemplateError(
                t(
                    "Campo desconocido «{{{name}}}». Campos disponibles: {fields}.",
                    name=field_name,
                    fields=PLACEHOLDERS_HELP,
                )
            )
        if format_spec or conversion:
            raise TemplateError(
                t(
                    "No se admiten formatos ni conversiones como {title!r} o {title:>10}; "
                    "usa solo el nombre del campo."
                )
            )
    return template


def render_template(template: str, values: dict) -> str:
    safe = {field: "" if values.get(field) is None else str(values.get(field)) for field in ALLOWED_FIELDS}
    return template.format_map(safe)


def _shorten(text: str, n: int) -> str:
    """Primeros ``n`` caracteres de ``text`` con puntos suspensivos si se recorta."""
    if n <= 0:
        return ""
    if n >= len(text):
        return text
    return text[:n].rstrip() + "…"


def _fit_field(template: str, values: dict, field: str, limit: int) -> dict:
    """Devuelve una copia de ``values`` con ``field`` recortado al máximo que quepa."""
    full = values[field]
    if not full:
        return values
    if x_length(render_template(template, values)) <= limit:
        return values  # ya cabe entero
    candidate = dict(values)
    candidate[field] = ""
    if x_length(render_template(template, candidate)) > limit:
        # Ni siquiera sin este campo cabe: no hay nada que recortar aquí.
        return values
    lo, hi = 1, len(full) - 1
    best_n = 0
    while lo <= hi:
        mid = (lo + hi) // 2
        trial = dict(values)
        trial[field] = _shorten(full, mid)
        if x_length(render_template(template, trial)) <= limit:
            best_n = mid
            lo = mid + 1
        else:
            hi = mid - 1
    result = dict(values)
    result[field] = _shorten(full, best_n)
    return result


def compose_post(template: str, values: dict, limit: int = X_LIMIT) -> str:
    """Renderiza la plantilla y recorta para intentar caber en X.

    Prioriza mantener el título completo y recorta el resumen con «…»; solo si
    el título por sí solo no cabe se recorta también el título. Si el texto
    literal de la plantilla ya supera el límite, devuelve la versión más corta
    posible; la interfaz avisará de que hay que editarla a mano.
    """
    template = validate_template(template)
    vals = {
        field: clean_text(values.get(field), max_len=None if field in ("link", "published") else 1000)
        for field in ALLOWED_FIELDS
    }
    # El enlace no se toca (solo se quitan espacios de los extremos).
    vals["link"] = str(values.get("link") or "").strip()
    vals["published"] = str(values.get("published") or "").strip()

    text = render_template(template, vals)
    if x_length(text) <= limit:
        return text

    # 1) Mantener el título entero y recortar el resumen con «…».
    summary_fit = _fit_field(template, vals, "summary", limit)
    text = render_template(template, summary_fit)
    if x_length(text) <= limit:
        return text

    # 2) El título completo no cabe ni sin resumen: recortar el título
    #    manteniendo el resumen intacto.
    title_fit = _fit_field(template, vals, "title", limit)
    text = render_template(template, title_fit)
    if x_length(text) <= limit:
        return text

    # 3) Ambos son demasiado largos: repartir el espacio disponible.
    blank = {field: vals[field] for field in ALLOWED_FIELDS}
    blank["title"] = ""
    blank["summary"] = ""
    base_text = render_template(template, blank)
    if x_length(base_text) > limit:
        # La plantilla (texto fijo + enlace) no cabe ni sin título ni resumen.
        return base_text

    title_alone = _fit_field(template, {**blank, "title": vals["title"]}, "title", limit)["title"]
    summary_alone = _fit_field(
        template, {**blank, "summary": vals["summary"]}, "summary", limit
    )["summary"]
    if not title_alone and not summary_alone:
        return base_text
    if not title_alone:
        return render_template(template, {**blank, "summary": summary_alone})
    if not summary_alone:
        return render_template(template, {**blank, "title": title_alone})

    # Mitad del título recortado como punto de partida; después el resumen
    # ocupa lo que necesita y el título recupera todo el espacio sobrante.
    with_half = {
        **blank,
        "title": _shorten(vals["title"], max(1, len(title_alone) // 2)),
        "summary": vals["summary"],
    }
    summary_fit = _fit_field(template, with_half, "summary", limit)
    final = _fit_field(template, {**summary_fit, "title": vals["title"]}, "title", limit)
    final_text = render_template(template, final)
    if x_length(final_text) <= limit:
        return final_text
    return render_template(template, summary_fit)


def intent_url(text: str) -> str:
    """URL del compositor oficial de X con el texto prerrellenado."""
    return "https://x.com/intent/post?text=" + quote(text, safe="")
