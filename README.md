<p align="center">
  <img src="publicarx/static/icon-192.png" alt="Icono de Sparrow" width="96" height="96">
</p>

<h1 align="center">Sparrow</h1>

<p align="center"><strong>Sparrow te avisa. Tú solo tienes que publicar.</strong></p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-2ee6a8?style=flat-square" alt="Licencia: MIT"></a>
  <a href="#requisitos"><img src="https://img.shields.io/badge/platform-Self--hosted-0078d4?style=flat-square" alt="Plataforma: autoalojado"></a>
  <a href="#desarrollo"><img src="https://img.shields.io/badge/built%20with-Python%20%2B%20Flask-3776ab?style=flat-square&amp;logo=python&amp;logoColor=white" alt="Hecho con Python + Flask"></a>
</p>

<p align="center"><strong>Español</strong> · <a href="README.en.md">English</a></p>

## Capturas

<p align="center">
  <img src="docs/screenshot.png" width="82%" alt="Panel de borradores de Sparrow, vacío tras la instalación">
</p>

<p align="center"><em>Panel de borradores de Sparrow (estado vacío tras la instalación).</em></p>

<p align="center">
  <img src="docs/fuentes.png" width="82%" alt="Pantalla de fuentes de Sparrow, vacía tras la instalación">
</p>

<p align="center"><em>Pantalla de fuentes, lista para añadir tu blog o tu canal de YouTube.</em></p>

## Qué es

Sparrow es una utilidad ligera y autoalojada que vigila tu **blog (RSS/Atom)** y tu **canal de YouTube** y te prepara borradores para publicar en X (Twitter) sin usar la API de X, sin claves de desarrollador y sin automatizar tu cuenta.

La idea es sencilla: cuando aparece una entrada o un vídeo nuevo, Sparrow redacta el texto con tu plantilla, lo recorta si hace falta para que quepa en 280 caracteres y te avisa. Tú entras en el panel, revisas el borrador y pulsas **«Publicar en X ↗»**. Eso abre el compositor oficial de X con el texto ya escrito; allí solo tienes que pulsar **«Publicar»** en tu propia sesión.

> **Coste 0 y sin riesgo para tu cuenta.** No se usa la API de X (que pasó a ser de pago por uso), no se guardan cookies ni contraseñas de X y no se automatiza el sitio web de X. La única acción de publicación la haces tú manualmente en la web oficial de X. Es la forma que las reglas de X permiten expresamente para herramientas que generan borradores.

## Características

- **Sin API de X ni claves de desarrollador**: el texto se publica desde el compositor oficial de X (`x.com/intent/post`); no se guardan cookies ni contraseñas de X.
- **Dos tipos de fuente**: feeds RSS/Atom (cada 5 minutos) y el feed público de YouTube (`youtube.com/feeds/videos.xml`, sin API key, cada 15 minutos).
- **Línea base automática**: la primera comprobación de una fuente registra lo ya publicado como `ignored`, sin llenar el panel de contenido antiguo.
- **Plantillas por fuente** con los campos `{title}`, `{link}`, `{summary}`, `{author}`, `{published}` y `{source}`.
- **Recorte automático a 280 caracteres** con la misma estimación de longitud que X (enlaces = 23; emojis y CJK = 2).
- **Panel para revisar y publicar**: editar, contador en vivo, «Publicar en X ↗», «Ya lo publiqué», «Descartar», «Guardar», «Copiar» y «Reabrir en X ↗».
- **Historial y registro de actividad**: últimos 200 borradores y últimas 500 entradas del registro.
- **Avisos opcionales por Telegram** con botones «Publicar en X ↗» y «Abrir panel».
- **Bilingüe ES/EN y tema claro/oscuro**, con detección del idioma del navegador y selector ES/EN.
- **Reintentos con espera exponencial** ante errores pasajeros (429/5xx) de los feeds.
- **Autoalojado y ligero**: un único proceso con Waitress y SQLite en modo WAL; Docker Compose o Python directo.

## Requisitos

- **Docker:** Docker Engine y el plugin `docker compose` (opción recomendada en Linux).
- **Python:** Python 3.11 o superior (probado con 3.12).
- **HTTPS (opcional):** si vas a usarlo desde fuera de casa, un proxy inverso (Caddy, Nginx, Traefik…) que termine TLS.
- Un navegador moderno para usar el panel.

## Instalación

### Opción A: Docker Compose (recomendada en Linux)

Requisitos: Docker Engine y el plugin `docker compose`.

```bash
cp .env.example .env
# Edita .env y pon una contraseña propia en PUBLICARX_PASSWORD
nano .env

docker compose up -d --build
docker compose logs -f
```

- La app queda escuchando en `http://127.0.0.1:8080` de la máquina anfitriona (solo local, no expuesta a Internet).
- Los datos (base de datos SQLite, clave de sesión y contraseña generada si no pusiste ninguna) se guardan en el volumen `publicarx_data`, montado en `/data` del contenedor.
- Comprueba el estado con `docker compose ps` (el contenedor tiene `healthcheck` contra `/healthz`).
- Para actualizar: `git pull`/copia los archivos nuevos y `docker compose up -d --build`.

Para usar un directorio del host en lugar del volumen con nombre, sustituye la línea del volumen por `- ./data:/data` y dale permisos al usuario del contenedor (`sudo mkdir -p data && sudo chown 10001:10001 data`).

### Opción B: Directamente con Python (Windows, Linux o macOS)

Requisitos: Python 3.11 o superior (probado con 3.12).

```powershell
# Windows (PowerShell)
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:PUBLICARX_PASSWORD = "mi-contraseña-larga"
python run.py
```

```bash
# Linux / macOS
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export PUBLICARX_PASSWORD="mi-contraseña-larga"
python run.py
```

Abre `http://127.0.0.1:8080` (o `http://localhost:8080`).

Si no defines `PUBLICARX_PASSWORD`, la app genera una contraseña aleatoria la primera vez y la guarda en `data/initial_password.txt` (permisos `600` en Linux/macOS). También genera `data/.secret_key` para firmar la cookie de sesión si no defines `PUBLICARX_SECRET_KEY`. **No pierdas ese archivo**: al cambiarlo se cierran todas las sesiones.

`run.py` levanta [Waitress](https://docs.pylonsproject.org/projects/waitress/) como servidor WSGI e inicia el vigilante en un hilo del mismo proceso. Es un único proceso ligero con SQLite en modo WAL.

### Ponerlo detrás de HTTPS (si lo vas a usar desde fuera de casa)

Sparrow no trae TLS. Lo habitual es ponerlo detrás de un proxy inverso (Caddy, Nginx, Traefik) que termine HTTPS y reenvíe a `127.0.0.1:8080`. Ejemplo de `Caddyfile`:

```caddyfile
sparrow.example.com {
    reverse_proxy 127.0.0.1:8080
}
```

En ese caso añade a `.env`:

```dotenv
PUBLICARX_BASE_URL=https://sparrow.example.com
PUBLICARX_SECURE_COOKIES=1
```

`PUBLICARX_BASE_URL` se usa para el botón «Abrir panel» de Telegram; `PUBLICARX_SECURE_COOKIES=1` marca la cookie de sesión como `Secure`.

## Uso

### Añadir tu blog (RSS/Atom)

1. Entra en **Fuentes → Añadir fuente**.
2. Elige **Feed RSS o Atom**, pon un nombre (p. ej. «Mi blog») y la URL del feed:
   - WordPress: normalmente `https://tu-blog.example/feed/`
   - Ghost: `https://tu-blog.example/rss/`
   - Substack: `https://tu-substack.substack.com/feed`
   - Blogger: `https://tu-blog.blogspot.com/feeds/posts/default?alt=rss`
   - Cualquier web con `<link rel="alternate" type="application/rss+xml">` en el `<head>`.
3. Deja la plantilla vacía para usar la de por defecto (`📰 {title}\n\n{summary}\n\n{link}`) o escribe la tuya.
4. Pulsa **Añadir fuente**. La primera comprobación (en unos segundos) registra las entradas actuales como línea base.

### Añadir tu canal de YouTube

Sparrow usa el feed público de YouTube (`youtube.com/feeds/videos.xml`), que **no requiere API key** y devuelve las últimas ~15 entradas del canal. En el campo de la fuente puedes pegar:

- El handle: `@micanal`
- La URL del canal: `https://www.youtube.com/@micanal` (o `/@micanal/videos`)
- La URL con ID: `https://www.youtube.com/channel/UC…`
- O el propio ID `UC…`

Si pegas el handle o una URL con `@`, Sparrow lee la página pública del canal para obtener el ID `UC…` y construye la URL del feed. Si YouTube no deja resolverlo (por ejemplo, por un bloqueo de consentimiento desde tu servidor), pega directamente la URL con `/channel/UC…` o el ID; puedes verlo en el código fuente de tu canal.

**Incluir Shorts**: por defecto la casilla está marcada y se usa el feed normal del canal (`?channel_id=UC…`), que incluye vídeos y Shorts. Si la desmarcas, se usa el feed de vídeos largos (`?playlist_id=UULF…`, sustituyendo `UC` por `UULF` en el ID). Para cambiar esta opción más adelante, elimina la fuente y vuelve a crearla.

### Plantillas

Cada fuente tiene su propia plantilla. Campos disponibles:

| Campo | Contenido |
|---|---|
| `{title}` | Título de la entrada o vídeo. |
| `{link}` | Enlace permanente. |
| `{summary}` | Resumen (RSS/Atom) o descripción del vídeo (YouTube), sin HTML y hasta 600 caracteres. |
| `{author}` | Autor o nombre del canal si el feed lo incluye. |
| `{published}` | Fecha de publicación en formato `AAAA-MM-DD` (UTC). |
| `{source}` | Nombre que le diste a la fuente en Sparrow. |

Plantillas por defecto:

- RSS/Atom: `📰 {title}\n\n{summary}\n\n{link}`
- YouTube: `🎬 {title}\n\n{summary}\n\n{link}`

Puedes usar `\n` reales (saltos de línea en el área de texto) y llaves dobles `{{` `}}` si necesitas una llave literal. Ejemplos:

```text
Nuevo en el blog: {title} — {link}
```

```text
🎬 {title}

{summary}

{link}
```

**Límite de 280 caracteres.** El contador usa la misma estimación que el servidor: los enlaces `http(s)://…` cuentan como 23 caracteres (como hace `t.co`), los emojis y caracteres CJK cuentan 2 y el resto 1. Si al aplicar la plantilla el texto se pasa:

1. Se recorta `{title}` con «…» manteniendo el resto intacto.
2. Si ni así cabe (porque el resumen completo ocupa demasiado), se mantiene el título entero y se recorta `{summary}`.
3. Si ambos son enormes, se reparte el espacio entre los dos.
4. El enlace nunca se recorta. Si el texto fijo de la plantilla (sin título ni resumen) ya supera 280, el borrador se crea con ese texto mínimo y el contador te avisará en rojo para que lo edites a mano.

La plantilla se valida al guardar: solo se admiten los campos anteriores, sin formatos ni conversiones. Si cambias la plantilla de una fuente, se aplica a los borradores que se creen a partir de ese momento; los pendientes conservan su texto.

### Revisar y publicar

- El panel **Borradores** muestra los pendientes y los abiertos en X. El número de la cabecera indica cuántos hay.
- El botón de **luna/sol** de la cabecera alterna entre **tema claro y oscuro**. La preferencia se guarda en el navegador; si nunca lo pulsas, se usa el tema del sistema.
- La interfaz está disponible en **español e inglés**. Al entrar se detecta el idioma del navegador o del sistema; puedes cambiarlo en cualquier momento con el selector **ES/EN** de la cabecera. La elección se recuerda en una cookie y también se usa para los avisos de Telegram y el registro de actividad.
- También puedes fijar el idioma inicial con `PUBLICARX_LANGUAGE=es` o `PUBLICARX_LANGUAGE=en`.
- Edita el texto si quieres; el contador se actualiza en vivo y los botones que abren/publican se desactivan si pasas de 280 (aunque el servidor también lo valida siempre).
- **«Publicar en X ↗»** guarda el texto, comprueba que cabe, marca el borrador como abierto y redirige al compositor oficial de X. Allí pulsa **«Publicar»**; Sparrow no puede saber si lo hiciste, así que al volver pulsa **«Ya lo publiqué»** para archivarlo. Si decides no publicarlo, pulsa **«Descartar»**.
- El botón **«Ya lo publiqué»** aparece siempre, también en los borradores **Pendientes**: úsalo si publicaste desde el botón «Publicar en X ↗» del aviso de Telegram o copiando el texto a mano. El aviso de Telegram abre directamente el compositor de X sin pasar por el panel, así que el borrador sigue como `pending` hasta que lo confirmas.
- Si cerraste X sin publicar, el borrador se queda como **«Abierto en X · confirma»** con las opciones **Reabrir en X ↗**, **Ya lo publiqué** y **Descartar**.
- **Probar fuente** lee el feed al momento y crea un borrador con su última entrada (las demás se registran como línea base para que no aparezcan luego). Si esa entrada ya tenía borrador, no lo duplica. Es la forma más rápida de comprobar que la plantilla y el feed funcionan.
- **Comprobar ahora** adelanta la siguiente comprobación al vigilante (se hace en unos segundos; recarga la página).
- Las fuentes pausadas no se comprueban y no generan borradores.

### Historial y registro

- **Historial** muestra los últimos 200 borradores publicados o descartados, con su texto y el botón **Volver a borrador** (vuelven a `pending`; si la entrada sigue en el feed, no se duplica porque se deduplica por identificador de la entrada).
- Debajo está el **registro de actividad** (últimas 500 entradas): línea base, borradores creados, errores de feeds, pruebas manuales, aperturas del compositor, publicaciones confirmadas, etc. Se muestra en la zona horaria configurada.

## Configuración

Variables de entorno:

| Variable | Por defecto | Descripción |
|---|---|---|
| `PUBLICARX_PASSWORD` | *(se genera)* | Contraseña de administración de la interfaz. Si está vacía, se genera y guarda en `DATA_DIR/initial_password.txt`. |
| `PUBLICARX_SECRET_KEY` | *(se genera)* | Clave para firmar la cookie de sesión. Si está vacía, se genera en `DATA_DIR/.secret_key`. |
| `PUBLICARX_DATA_DIR` | `./data` (`/data` en Docker) | Directorio de datos (SQLite, clave, contraseña inicial). |
| `PUBLICARX_HOST` | `127.0.0.1` (`0.0.0.0` en Docker) | Interfaz de escucha de Waitress. Usa `127.0.0.1` si no hay proxy delante; dentro del contenedor es necesario `0.0.0.0`. |
| `PUBLICARX_PORT` | `8080` | Puerto de escucha. |
| `PUBLICARX_BASE_URL` | vacío | URL pública de la app (sin barra final), usada en avisos de Telegram. |
| `PUBLICARX_TIMEZONE` | `UTC` | Zona horaria para mostrar fechas en la interfaz (p. ej. `Europe/Madrid`, `America/Bogota`). En la base de datos todo se guarda en UTC. |
| `PUBLICARX_LANGUAGE` | `es` | Idioma inicial para el worker, los avisos de Telegram y el registro de actividad (`es` o `en`). El idioma de la interfaz se detecta del navegador o se elige con el selector ES/EN. |
| `PUBLICARX_SECURE_COOKIES` | `0` | Ponlo a `1` si sirves la app detrás de HTTPS. |
| `PUBLICARX_FEED_TIMEOUT` | `20` | Timeout en segundos por petición a un feed. |
| `PUBLICARX_MAX_FEED_BYTES` | `2097152` (2 MB) | Tamaño máximo aceptado para un feed. |
| `TELEGRAM_BOT_TOKEN` | vacío | Opcional: token de bot de Telegram para avisos de borradores nuevos. |
| `TELEGRAM_CHAT_ID` | vacío | Opcional: tu chat_id (o el de un grupo) donde recibir el aviso. |

En Docker Compose estas variables se leen del archivo `.env` (`env_file: .env`).

### Avisos opcionales por Telegram

Sparrow puede avisarte cuando crea borradores nuevos:

1. Crea un bot con [@BotFather](https://t.me/BotFather) y copia el token.
2. Inicia una conversación con tu bot y obtén tu `chat_id` (por ejemplo con [@userinfobot](https://t.me/userinfobot) o el método `getUpdates`).
3. Rellena `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` en `.env` y reinicia.

Cada aviso incluye un botón **«Publicar en X ↗»** que abre el compositor oficial con el texto ya puesto (es un enlace `x.com/intent/post`, no una acción que cambie nada en tu cuenta ni en la app) y, si defines `PUBLICARX_BASE_URL`, otro botón **«Abrir panel»**. Si Telegram falla, el borrador se crea igualmente y el fallo solo se anota en el log. Se envían como máximo 5 avisos por comprobación.

## Privacidad y seguridad

- **Sin credenciales de X**: no hay claves, tokens, cookies de navegador ni contraseñas de X en ningún sitio. Tampoco se usan servicios de terceros para publicar.
- **Acceso protegido por contraseña** con sesión firmada (cookie `HttpOnly`, `SameSite=Lax`, y `Secure` si la activas). Los POST están protegidos con token CSRF; las rutas que cambian estado solo aceptan POST (nunca enlaces GET que puedan preactivarse).
- **Límite de intentos de acceso**: 10 fallos por IP en 10 minutos (el contador vive en memoria del proceso; se reinicia al reiniciar la app).
- **Cabeceras de seguridad**: CSP sin scripts inline (`script-src 'self'`), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Cache-Control: no-store`.
- **Todo se queda en tu servidor**: los borradores, el historial y el registro viven en `DATA_DIR/publicarx.db` (SQLite). El HTML de los feeds se limpia antes de guardar títulos y resúmenes; las plantillas no se evalúan como código, solo sustituyen campos permitidos.
- **Miniaturas**: las imágenes de los borradores no se descargan ni se suben; solo se muestra la URL de la miniatura que venga en el feed, con `referrerpolicy="no-referrer"`.
- **Limitaciones a tener en cuenta**:
  - Es una herramienta para **una sola persona** (una contraseña, sin cuentas múltiples). No la expongas directamente a Internet sin HTTPS y sin una contraseña fuerte.
  - Sparrow no publica por ti: el paso final de pulsar «Publicar» en X es manual y no puede automatizarse sin la API de pago.
  - El texto del feed de YouTube solo trae las últimas ~15 entradas y puede fallar de forma intermitente (503/404); el vigilante lo reintenta con espera creciente.
  - El contador de caracteres es una estimación fiel de las reglas de X (enlaces = 23, CJK/emoji = 2), pero X puede aplicar matices propios (por ejemplo con ciertos dominios); si el compositor de X te avisa de que te pasas, recorta el texto en el panel.
  - El feed de YouTube no incluye los Shorts de forma fiable si el canal no los publica en el feed general; la opción «Incluir Shorts» solo elige entre `channel_id` y `playlist_id=UULF…`.

## Copias de seguridad y mantenimiento

- **Docker (volumen con nombre)**: con la app detenida la copia es consistente (SQLite en modo WAL):
  ```bash
  docker compose stop
  docker volume ls                      # localiza el volumen, p. ej. publicarx_publicarx_data
  docker run --rm -v publicarx_publicarx_data:/data:ro -v "$PWD":/backup alpine cp -a /data /backup/data-backup
  docker compose start
  ```
  Para restaurar, con el servicio parado, copia el contenido de `data-backup` de vuelta al volumen (o vuelve a montar esa carpeta).
- **Instalación directa**: detén la app y copia la carpeta `data/` (contiene `publicarx.db`, `.secret_key` e `initial_password.txt` si se generó).
- La base de datos usa SQLite en modo WAL (`publicarx.db`, `publicarx.db-wal`, `publicarx.db-shm`): copia siempre la carpeta completa con la app detenida.
- Para empezar de cero: borra el volumen o la carpeta `data/` y reinicia.

## Solución de problemas

| Síntoma | Causa probable y solución |
|---|---|
| «No se pudo leer el feed: El servidor respondió HTTP 403/404…» | La URL del feed no es la correcta o el servidor bloquea clientes automáticos. Comprueba la URL en el navegador; en WordPress prueba `/feed/`, en Ghost `/rss/`. |
| «El contenido no parece un feed RSS o Atom válido» | La URL devuelve HTML (p. ej. una página de inicio o un captcha) en lugar de XML. Usa la URL exacta del feed. |
| YouTube responde HTTP 503/404 de forma intermitente | Es habitual en el feed público de YouTube. Sparrow lo reintenta en la misma petición (hasta 3 intentos) y luego con espera creciente. Vuelve a pulsar «Probar fuente» o «Comprobar ahora» pasados unos minutos. |
| «No se encontró el ID del canal para @handle» | YouTube pudo mostrar una página de consentimiento o distinta estructura. Pega la URL completa con `/channel/UC…` o el ID `UC…` (lo encuentras en el código fuente del canal, buscando `channel_id`). |
| No aparecen borradores de mi blog | La primera comprobación solo registra la línea base. Publica una entrada nueva (o pulsa **Probar fuente** para forzar un borrador con la última). Revisa el registro de actividad por si hubo errores. |
| El botón «Publicar en X» está desactivado | El texto supera los 280 caracteres (contador en rojo). Recorta o pulsa «Guardar» y edita hasta que baje de 280. |
| No llegan avisos de Telegram | Revisa `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID`, que hayas iniciado conversación con el bot y los logs del contenedor. |
| He perdido la contraseña | Si la generó la app, está en `DATA_DIR/initial_password.txt`. Si la definiste en `.env`, cámbiala ahí y reinicia. |
| «Demasiados intentos fallidos» al entrar | Espera unos minutos. El límite es de 10 fallos por IP cada 10 minutos (en memoria). |

## Desarrollo

### Pruebas

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q
```

La suite (177 pruebas) cubre: composición y recorte de textos con el límite de X, lectura de RSS/Atom y del feed de YouTube, reintentos y validación de tamaño, línea base, creación y deduplicación de borradores, espera exponencial, hilo del vigilante, notificaciones de Telegram (simuladas), autenticación, CSRF, límite de intentos, validaciones, todas las rutas de borradores y fuentes, y la interfaz bilingüe (detección del idioma del navegador, selector ES/EN y mensajes en inglés). Los tests no necesitan red: las llamadas HTTP se simulan con `httpx.MockTransport` o monkeypatch.

### Estructura del proyecto

```text
publicarx/
  __init__.py      Fábrica de la app Flask, cabeceras de seguridad, filtros de plantilla
  config.py        Configuración a partir de variables de entorno
  db.py            Esquema SQLite (WAL), conexión por petición y registro de actividad
  feeds.py         Descarga condicional de feeds, parseo RSS/Atom y YouTube, resolución de canales
  i18n.py          Traducciones español/inglés, detección del idioma y textos de la interfaz
  posting.py       Plantillas, contador de 280 caracteres, recorte y URL del compositor de X
  worker.py        Hilo vigilante: línea base, borradores nuevos, reintentos con espera exponencial
  notify.py        Avisos opcionales por Telegram
  routes.py        Rutas web (login, borradores, fuentes, historial) y CSRF
  templates/       Plantillas Jinja2 (panel, fuentes, historial, login, errores)
  static/          CSS y JS mínimos, sin CDN ni dependencias externas
run.py             Arranque de Waitress + worker
tests/             Suite de pytest
Dockerfile, docker-compose.yml, .env.example
requirements.txt, requirements-dev.txt
```

### Endpoints

| Método | Ruta | Descripción |
|---|---|---|
| GET | `/login` | Formulario de acceso. |
| POST | `/login` | Inicio de sesión (CSRF + límite de intentos). |
| POST | `/logout` | Cierre de sesión. |
| GET | `/language/<lang>` | Cambiar el idioma de la interfaz (`es` o `en`); guarda la cookie y la preferencia. |
| GET | `/` | Panel de borradores pendientes/abiertos. |
| POST | `/drafts/<id>` | Guardar texto del borrador. |
| POST | `/drafts/<id>/open` | Validar, marcar como abierto y redirigir (303) al compositor de X. |
| POST | `/drafts/<id>/published` | Marcar como publicado. |
| POST | `/drafts/<id>/discard` | Descartar borrador. |
| POST | `/drafts/<id>/restore` | Restaurar un publicado/descartado a borrador. |
| GET | `/history` | Publicados, descartados y registro de actividad. |
| GET | `/sources` | Lista de fuentes. |
| GET/POST | `/sources/new` | Añadir fuente RSS o YouTube. |
| GET/POST | `/sources/<id>/edit` | Editar nombre y plantilla. |
| POST | `/sources/<id>/check` | Programar comprobación inmediata. |
| POST | `/sources/<id>/test` | Crear borrador ahora con la última entrada. |
| POST | `/sources/<id>/toggle` | Pausar o reactivar. |
| POST | `/sources/<id>/delete` | Eliminar fuente (y sus borradores). |
| GET | `/healthz` | Salud del servicio (sin autenticación). |

## Licencia

MIT © 2026 Jose Angel (WaPeR). Consulta [LICENSE](LICENSE).
