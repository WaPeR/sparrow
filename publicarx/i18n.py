"""Idiomas de Sparrow: español (principal) e inglés.

El idioma se elige, por este orden:
1. La cookie guardada al usar el selector de idioma.
2. El idioma del navegador/sistema (cabecera ``Accept-Language``).
3. El último idioma guardado en la tabla ``settings`` (para el worker/Telegram).
4. ``PUBLICARX_LANGUAGE`` o español por defecto.

Las claves del catálogo son el texto original en español; ``t()`` devuelve
ese mismo texto en español o su traducción al inglés.
"""
from __future__ import annotations

from flask import current_app, has_app_context, has_request_context, request

LANGUAGE_COOKIE = "sparrow_lang"
DEFAULT_LANGUAGE = "es"
SUPPORTED_LANGUAGES = ("es", "en")

# Traducciones al inglés. La clave es el texto original en español.
EN: dict[str, str] = {
    # ---------- Marca y navegación ----------
    "Sparrow": "Sparrow",
    "Sparrow te avisa. Tú solo tienes que publicar.": (
        "Sparrow gives you a heads-up. All you have to do is publish."
    ),
    "Borradores": "Drafts",
    "Fuentes": "Sources",
    "Historial": "History",
    "Salir": "Sign out",
    "Principal": "Main",
    "Idioma": "Language",
    "Activar tema oscuro": "Switch to dark theme",
    "Activar tema claro": "Switch to light theme",
    "Publicación asistida: el texto se abre en el compositor oficial de X y tú confirmas. "
    "Esta aplicación no usa la API de X ni guarda credenciales de tu cuenta.": (
        "Assisted publishing: the text opens in X's official composer and you confirm. "
        "This app does not use the X API or store your account credentials."
    ),
    # ---------- Acceso ----------
    "Entrar": "Sign in",
    "Introduce la contraseña de administración para revisar borradores y fuentes.": (
        "Enter the admin password to review drafts and sources."
    ),
    "Contraseña": "Password",
    "Contraseña incorrecta.": "Incorrect password.",
    "Demasiados intentos fallidos. Espera unos minutos antes de volver a intentarlo.": (
        "Too many failed attempts. Wait a few minutes before trying again."
    ),
    # ---------- Errores HTTP y seguridad ----------
    "Solicitud incorrecta": "Bad request",
    "La petición no es válida. Vuelve atrás e inténtalo de nuevo.": (
        "The request is invalid. Go back and try again."
    ),
    "Acceso denegado": "Access denied",
    "No tienes permiso para ver esta página.": "You do not have permission to view this page.",
    "Página no encontrada": "Page not found",
    "La dirección que buscas no existe o ha cambiado.": (
        "The address you are looking for does not exist or has changed."
    ),
    "Método no permitido": "Method not allowed",
    "Esta acción no se puede hacer desde esa dirección.": (
        "This action cannot be performed from that address."
    ),
    "Solicitud demasiado grande": "Request too large",
    "El contenido enviado es demasiado grande.": "The submitted content is too large.",
    "Demasiadas peticiones": "Too many requests",
    "Espera un momento antes de volver a intentarlo.": "Wait a moment before trying again.",
    "Error interno": "Internal error",
    "Algo ha fallado en el servidor. Inténtalo de nuevo en unos minutos.": (
        "Something went wrong on the server. Try again in a few minutes."
    ),
    "Token de seguridad inválido o caducado. Recarga la página e inténtalo de nuevo.": (
        "Invalid or expired security token. Reload the page and try again."
    ),
    "Volver a borradores": "Back to drafts",
    "Ir a la pantalla de entrada": "Go to sign-in",
    # ---------- Panel de borradores ----------
    "Revisa el texto y pulsa «Publicar en X»: se abrirá el compositor oficial con todo listo. "
    "Allí solo tienes que pulsar «Publicar». Si ya publicaste desde el aviso de Telegram, "
    "marca «Ya lo publiqué».": (
        "Review the text and click “Publish on X”: the official composer will open with everything "
        "ready. There you only have to click “Post”. If you already published from the Telegram "
        "notification, mark “I already posted it”."
    ),
    "Gestionar fuentes": "Manage sources",
    "No hay borradores pendientes": "No pending drafts",
    "Cuando tu blog publique una entrada nueva o tu canal suba un vídeo, aparecerá aquí un "
    "borrador listo para revisar y publicar en X.": (
        "When your blog publishes a new post or your channel uploads a video, a draft ready to "
        "review and publish on X will appear here."
    ),
    "Añadir una fuente": "Add a source",
    "Abierto en X · confirma": "Opened in X · confirm",
    "Pendiente": "Pending",
    "Texto para X": "Text for X",
    "Guardar": "Save",
    "Copiar": "Copy",
    "Copiado": "Copied",
    "Acorta el texto: supera el límite de X.": "Shorten the text: it exceeds the X limit.",
    "Publicar en X ↗": "Publish on X ↗",
    "Reabrir en X ↗": "Reopen in X ↗",
    "Ya lo publiqué": "I already posted it",
    "Márcalo si ya lo publicaste en X (también desde el aviso de Telegram)": (
        "Mark this if you already published it on X (including from the Telegram notification)"
    ),
    "Descartar": "Discard",
    "¿Descartar este borrador? Podrás recuperarlo desde Historial.": (
        "Discard this draft? You can restore it from History."
    ),
    "Se abrió el compositor de X. Si ya pulsaste «Publicar» allí, marca «Ya lo publiqué». "
    "Si no, puedes reabrirlo o editar el texto y volver a intentarlo.": (
        "The X composer was opened. If you already clicked “Post” there, mark “I already posted "
        "it”. Otherwise, you can reopen it or edit the text and try again."
    ),
    # ---------- Fuentes ----------
    "El feed RSS o Atom de tu blog y el feed público de tu canal de YouTube. Sin claves ni API.": (
        "The RSS or Atom feed of your blog and the public feed of your YouTube channel. "
        "No keys or API required."
    ),
    "Añadir fuente": "Add source",
    "Todavía no hay fuentes": "No sources yet",
    "Añade el RSS de tu blog y/o tu canal de YouTube. En la primera comprobación se registra lo "
    "ya publicado como línea base, así que no se crearán borradores de contenido antiguo.": (
        "Add your blog's RSS feed and/or your YouTube channel. The first check records what is "
        "already published as a baseline, so no drafts will be created for old content."
    ),
    "Añadir la primera fuente": "Add the first source",
    "Pausada": "Paused",
    "pendientes": "pending",
    "publicados": "published",
    "Último error: {error}": "Last error: {error}",
    "Esperando la primera comprobación: las entradas actuales se registrarán como línea base y "
    "no se convertirán en borradores.": (
        "Waiting for the first check: current entries will be recorded as a baseline and will "
        "not become drafts."
    ),
    "Última comprobación:": "Last check:",
    "nunca": "never",
    "Última correcta:": "Last successful:",
    "Fallos seguidos:": "Consecutive failures:",
    "Comprobar ahora": "Check now",
    "Se leerá el feed ahora y se creará un borrador con su última entrada. ¿Continuar?": (
        "The feed will be read now and a draft will be created from its latest entry. Continue?"
    ),
    "Crear borrador con la última entrada": "Create draft from latest entry",
    "Editar": "Edit",
    "Pausar": "Pause",
    "Activar": "Resume",
    "¿Eliminar «{name}»? Se borrarán también sus borradores y su historial.": (
        "Delete “{name}”? Its drafts and history will also be deleted."
    ),
    "Eliminar": "Delete",
    # ---------- Formulario de fuente ----------
    "Editar fuente": "Edit source",
    "Cada fuente se comprueba sola: el feed del blog cada 5 minutos y el de YouTube cada 15.": (
        "Each source is checked automatically: blog feeds every 5 minutes and YouTube feeds "
        "every 15."
    ),
    "Cambia el nombre o la plantilla de la fuente.": "Change the source name or template.",
    "← Volver a fuentes": "← Back to sources",
    "Nombre": "Name",
    "Mi blog / Mi canal": "My blog / My channel",
    "Solo para ti: aparece en el panel y en la etiqueta de la fuente.": (
        "Just for you: it appears on the dashboard and as the source label."
    ),
    "Tipo de fuente": "Source type",
    "Feed RSS o Atom (blog, web…)": "RSS or Atom feed (blog, website…)",
    "Canal de YouTube": "YouTube channel",
    "URL del feed o canal de YouTube": "Feed URL or YouTube channel",
    "https://tu-blog.example/feed/  ·  @micanal  ·  https://youtube.com/@micanal": (
        "https://your-blog.example/feed/  ·  @mychannel  ·  https://youtube.com/@mychannel"
    ),
    "la URL del feed (en WordPress suele ser": "the feed URL (on WordPress it is usually",
    "en Ghost,": "on Ghost,",
    "el @handle, la URL del canal o su ID (empieza por": (
        "the @handle, the channel URL or its ID (starts with"
    ),
    "Se usa el feed público del canal, sin API key.": (
        "The channel's public feed is used, with no API key."
    ),
    "Incluir Shorts": "Include Shorts",
    "Si lo desmarcas se usa el feed de vídeos que no son Shorts. Puedes cambiarlo eliminando la "
    "fuente y volviéndola a crear.": (
        "If unchecked, the feed of non-Shorts videos is used. You can change this by deleting "
        "the source and creating it again."
    ),
    "Tipo y feed": "Type and feed",
    "Para cambiar el feed o el tipo, elimina la fuente y vuelve a crearla.": (
        "To change the feed or type, delete the source and create it again."
    ),
    "Plantilla del post": "Post template",
    "(opcional)": "(optional)",
    "Déjalo vacío para usar la plantilla por defecto del tipo elegido. Campos disponibles:": (
        "Leave empty to use the default template for the selected type. Available fields:"
    ),
    "Si el texto se pasa de 280 caracteres en X, se recorta el título (o el resumen) "
    "automáticamente; los enlaces cuentan 23.": (
        "If the text exceeds 280 characters on X, the title (or summary) is trimmed "
        "automatically; links count as 23."
    ),
    "La nueva plantilla solo se aplica a los borradores que se creen a partir de ahora; los "
    "pendientes conservan su texto.": (
        "The new template only applies to drafts created from now on; pending drafts keep "
        "their text."
    ),
    "Guardar cambios": "Save changes",
    "Cancelar": "Cancel",
    # ---------- Historial ----------
    "Publicaciones confirmadas, borradores descartados y registro de actividad.": (
        "Confirmed publications, discarded drafts and activity log."
    ),
    "Publicados y descartados": "Published and discarded",
    "Todavía no has marcado ningún borrador como publicado ni lo has descartado.": (
        "You have not marked any draft as published or discarded yet."
    ),
    "Publicado": "Published",
    "Descartado": "Discarded",
    "Volver a borrador": "Back to draft",
    "Registro de actividad": "Activity log",
    "Sin actividad todavía.": "No activity yet.",
    "Hora": "Time",
    "Nivel": "Level",
    "Mensaje": "Message",
    # ---------- Mensajes de rutas ----------
    "Este borrador ya no está pendiente. Puedes recuperarlo desde Historial.": (
        "This draft is no longer pending. You can restore it from History."
    ),
    "Este borrador ya no está pendiente.": "This draft is no longer pending.",
    "El texto no puede estar vacío.": "The text cannot be empty.",
    "El texto es demasiado largo (máximo {max} caracteres).": (
        "The text is too long (maximum {max} characters)."
    ),
    "El texto ocupa {length} caracteres de X y el límite es {limit}. Acórtalo antes de "
    "continuar.": (
        "The text takes {length} characters on X and the limit is {limit}. Shorten it before "
        "continuing."
    ),
    "Borrador guardado.": "Draft saved.",
    "Marcado como publicado. ¡Bien hecho!": "Marked as published. Well done!",
    "Borrador descartado. Puedes recuperarlo desde Historial.": (
        "Draft discarded. You can restore it from History."
    ),
    "Solo se pueden restaurar borradores publicados o descartados.": (
        "Only published or discarded drafts can be restored."
    ),
    "Borrador restaurado en la cola de pendientes.": "Draft restored to the pending queue.",
    "Ponle un nombre a la fuente (por ejemplo: Blog o Canal de YouTube).": (
        "Give the source a name (for example: Blog or YouTube channel)."
    ),
    "El nombre es demasiado largo (máximo 100 caracteres).": (
        "The name is too long (maximum 100 characters)."
    ),
    "Tipo de fuente no válido.": "Invalid source type.",
    "Ya existe una fuente con ese feed.": "A source with that feed already exists.",
    "Fuente añadida. En su primera comprobación se registrarán las entradas actuales como "
    "línea base y no se creará ningún borrador de lo ya publicado.": (
        "Source added. On its first check, current entries will be recorded as a baseline and "
        "no drafts will be created for what is already published."
    ),
    "El nombre no puede estar vacío.": "The name cannot be empty.",
    "Fuente actualizada. La nueva plantilla se aplicará a los borradores que se creen a partir "
    "de ahora.": (
        "Source updated. The new template will apply to drafts created from now on."
    ),
    "La fuente está pausada; actívala para poder comprobarla.": (
        "The source is paused; resume it to check it."
    ),
    "Comprobación programada. Se hará en unos segundos; recarga la página para ver el "
    "resultado.": (
        "Check scheduled. It will run in a few seconds; reload the page to see the result."
    ),
    "Fuente pausada.": "Source paused.",
    "Fuente reactivada; se comprobará en unos segundos.": (
        "Source resumed; it will be checked in a few seconds."
    ),
    "Fuente eliminada junto con sus borradores e historial.": (
        "Source deleted along with its drafts and history."
    ),
    # ---------- Registro de actividad ----------
    "Error al comprobar la fuente: {error}": "Error checking source: {error}",
    "Error inesperado al leer el feed: {error}": "Unexpected error reading the feed: {error}",
    "Error inesperado al interpretar el feed: {error}": (
        "Unexpected error parsing the feed: {error}"
    ),
    "Línea base registrada: {n} entrada(s) actuales; no se crearán borradores de lo ya "
    "publicado.": (
        "Baseline recorded: {n} current entry(ies); no drafts will be created for what is "
        "already published."
    ),
    "{n} borrador(es) nuevo(s) creado(s) para revisar.": "{n} new draft(s) created for review.",
    "Error al guardar los borradores: {error}": "Error saving drafts: {error}",
    "Prueba manual fallida: {error}": "Manual test failed: {error}",
    "Borrador de prueba creado a partir de: {title}": "Test draft created from: {title}",
    "Compositor de X abierto para: {title}": "X composer opened for: {title}",
    "Publicación confirmada manualmente: {title}": "Publication confirmed manually: {title}",
    "Borrador descartado: {title}": "Draft discarded: {title}",
    "Borrador restaurado: {title}": "Draft restored: {title}",
    "Fuente añadida: {name} ({platform}).": "Source added: {name} ({platform}).",
    "Fuente actualizada: {name}.": "Source updated: {name}.",
    "Fuente pausada: {name}.": "Source paused: {name}.",
    "Fuente reactivada: {name}.": "Source resumed: {name}.",
    "Fuente eliminada: {name}.": "Source deleted: {name}.",
    # ---------- Worker / prueba de fuente ----------
    "La fuente no existe.": "The source does not exist.",
    "No se pudo leer el feed: {error}": "Could not read the feed: {error}",
    "El feed no contiene entradas.": "The feed contains no entries.",
    "La última entrada no tiene título ni enlace utilizables.": (
        "The latest entry has no usable title or link."
    ),
    "Borrador de prueba creado con la última entrada del feed.": (
        "Test draft created from the latest entry in the feed."
    ),
    "La última entrada ya tiene un borrador; no se ha duplicado.": (
        "The latest entry already has a draft; it was not duplicated."
    ),
    "No se pudo guardar el borrador de prueba: {error}": (
        "Could not save the test draft: {error}"
    ),
    # ---------- Feeds ----------
    "Indica la URL del feed.": "Enter the feed URL.",
    "La URL del feed es demasiado larga.": "The feed URL is too long.",
    "La URL del feed no puede contener espacios.": "The feed URL cannot contain spaces.",
    "La URL del feed debe empezar por http:// o https://.": (
        "The feed URL must start with http:// or https://."
    ),
    "El feed supera el tamaño máximo permitido ({mb} MB).": (
        "The feed exceeds the maximum allowed size ({mb} MB)."
    ),
    "El servidor respondió HTTP {status}.": "The server responded with HTTP {status}.",
    "El servidor devolvió una respuesta vacía.": "The server returned an empty response.",
    "Tiempo de espera agotado al contactar con el feed.": (
        "Timed out while contacting the feed."
    ),
    "No se pudo conectar con el feed: {error}": "Could not connect to the feed: {error}",
    "El servidor no devolvió una respuesta válida.": (
        "The server did not return a valid response."
    ),
    "El contenido no parece un feed RSS o Atom válido{detail}.": (
        "The content does not look like a valid RSS or Atom feed{detail}."
    ),
    "Indica el canal de YouTube (@handle, URL o ID UC…).": (
        "Enter the YouTube channel (@handle, URL or UC… ID)."
    ),
    "El @handle de YouTube no parece válido.": "The YouTube @handle does not look valid.",
    "URL de YouTube no reconocida. Usa https://youtube.com/@tu-canal, "
    "https://youtube.com/channel/UC… o el @handle.": (
        "Unrecognized YouTube URL. Use https://youtube.com/@your-channel, "
        "https://youtube.com/channel/UC… or the @handle."
    ),
    "No se reconoce el canal. Usa el @handle, la URL del canal o su ID UC….": (
        "Unrecognized channel. Use the @handle, the channel URL or its UC… ID."
    ),
    "YouTube redirigió a la página de consentimiento; no se pudo leer el canal.": (
        "YouTube redirected to the consent page; the channel could not be read."
    ),
    "YouTube respondió HTTP {status} al buscar el canal @{handle}.": (
        "YouTube responded with HTTP {status} while looking up the channel @{handle}."
    ),
    "No se pudo conectar con YouTube para resolver @{handle}: {error}": (
        "Could not connect to YouTube to resolve @{handle}: {error}"
    ),
    "No se encontró el ID del canal para @{handle}. Prueba a pegar la URL con "
    "/channel/UC… o el ID que empieza por UC.": (
        "Could not find the channel ID for @{handle}. Try pasting the URL with /channel/UC… "
        "or the ID starting with UC."
    ),
    "El ID del canal de YouTube no es válido.": "The YouTube channel ID is not valid.",
    # ---------- Plantillas de post ----------
    "La plantilla no puede estar vacía.": "The template cannot be empty.",
    "La plantilla es demasiado larga (máximo 1000 caracteres).": (
        "The template is too long (maximum 1000 characters)."
    ),
    "La plantilla no es válida: revisa las llaves «{» y «}».": (
        "The template is not valid: check the “{” and “}” braces."
    ),
    "No se admiten posiciones vacías ni numeradas; usa los campos con nombre:": (
        "Empty or numbered positions are not allowed; use the named fields:"
    ),
    "Campo desconocido «{{{name}}}». Campos disponibles: {fields}.": (
        "Unknown field “{{{name}}}”. Available fields: {fields}."
    ),
    "No se admiten formatos ni conversiones como {title!r} o {title:>10}; usa solo el nombre "
    "del campo.": (
        "Formats and conversions such as {title!r} or {title:>10} are not allowed; use only "
        "the field name."
    ),
    # ---------- Telegram ----------
    "Fuente": "Source",
    "🆕 Nuevo borrador para X · {source}\n\n{text}": (
        "🆕 New draft for X · {source}\n\n{text}"
    ),
    "Abrir panel": "Open dashboard",
}


def normalize_language(value: str | None) -> str | None:
    """Devuelve 'es' o 'en' a partir de un código tipo es-ES / en_US, o None."""
    if not value:
        return None
    code = str(value).strip().lower().replace("_", "-").split("-")[0]
    return code if code in SUPPORTED_LANGUAGES else None


def parse_accept_language(header: str | None) -> str | None:
    """Elige el idioma soportado con mayor prioridad de la cabecera Accept-Language."""
    if not header:
        return None
    candidates: list[tuple[float, int, str]] = []
    for index, part in enumerate(header.split(",")):
        chunk = part.strip()
        if not chunk:
            continue
        pieces = [piece.strip() for piece in chunk.split(";")]
        lang = normalize_language(pieces[0])
        if not lang:
            continue
        quality = 1.0
        for piece in pieces[1:]:
            if piece.lower().startswith("q="):
                try:
                    quality = float(piece[2:])
                except ValueError:
                    quality = 0.0
        if quality > 0:
            candidates.append((quality, -index, lang))
    if not candidates:
        return None
    candidates.sort(reverse=True)
    return candidates[0][2]


def saved_language() -> str | None:
    """Último idioma guardado en la base de datos (lo usan worker y Telegram)."""
    if not has_app_context():
        return None
    try:
        from .db import get_db

        row = get_db().execute("SELECT value FROM settings WHERE key = 'language'").fetchone()
        if row:
            return normalize_language(row[0])
    except Exception:  # pragma: no cover - la interfaz nunca debe romperse por esto
        return None
    return None


def get_locale() -> str:
    if has_request_context():
        cookie = normalize_language(request.cookies.get(LANGUAGE_COOKIE))
        if cookie:
            return cookie
        browser = parse_accept_language(request.headers.get("Accept-Language"))
        if browser:
            return browser
    saved = saved_language()
    if saved:
        return saved
    if has_app_context():
        configured = normalize_language(current_app.config.get("LANGUAGE"))
        if configured:
            return configured
    return DEFAULT_LANGUAGE


def t(message: str, **kwargs) -> str:
    """Traduce ``message`` al idioma actual y sustituye los placeholders con kwargs."""
    text = EN.get(message, message) if get_locale() == "en" else message
    if kwargs:
        try:
            return text.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            return text
    return text
