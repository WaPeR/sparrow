<p align="center">
  <img src="publicarx/static/icon-192.png" alt="Sparrow icon" width="96" height="96">
</p>

<h1 align="center">Sparrow</h1>

<p align="center"><strong>Sparrow gives you a heads-up. All you have to do is publish.</strong></p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-2ee6a8?style=flat-square" alt="License: MIT"></a>
  <a href="#requirements"><img src="https://img.shields.io/badge/platform-Self--hosted-0078d4?style=flat-square" alt="Platform: self-hosted"></a>
  <a href="#development"><img src="https://img.shields.io/badge/built%20with-Python%20%2B%20Flask-3776ab?style=flat-square&amp;logo=python&amp;logoColor=white" alt="Built with Python + Flask"></a>
</p>

<p align="center"><a href="README.md">Español</a> · <strong>English</strong></p>

## Screenshots

<p align="center">
  <img src="docs/screenshot.en.png" width="82%" alt="Sparrow drafts dashboard, empty after installation">
</p>

<p align="center"><em>Sparrow drafts dashboard (empty state after installation).</em></p>

<p align="center">
  <img src="docs/fuentes.en.png" width="82%" alt="Sparrow sources screen, empty after installation">
</p>

<p align="center"><em>Sources screen, ready for your blog or your YouTube channel.</em></p>

## What it is

Sparrow is a lightweight, self-hosted utility that watches your **blog (RSS/Atom)** and your **YouTube channel** and prepares drafts for publishing on X (Twitter) without using the X API, without developer keys and without automating your account.

The idea is simple: when a new post or video appears, Sparrow writes the text using your template, trims it if needed to fit 280 characters and notifies you. You open the dashboard, review the draft and click **“Publish on X ↗”**. That opens X's official composer with the text already written; there you only have to click **“Post”** in your own session.

> **Zero cost and no risk to your account.** The X API is not used (it became pay-per-use), no X cookies or passwords are stored and the X website is not automated. The only publishing action is performed manually by you on the official X website. This is the way X's rules expressly allow for tools that generate drafts.

## Features

- **No X API or developer keys**: text is published from X's official composer (`x.com/intent/post`); no X cookies or passwords are stored.
- **Two kinds of sources**: RSS/Atom feeds (every 5 minutes) and YouTube's public feed (`youtube.com/feeds/videos.xml`, no API key, every 15 minutes).
- **Automatic baseline**: a source's first check records what is already published as `ignored`, so the dashboard is not flooded with old content.
- **Per-source templates** with the fields `{title}`, `{link}`, `{summary}`, `{author}`, `{published}` and `{source}`.
- **Automatic trimming to 280 characters** using the same length estimate as X (links = 23; emojis and CJK = 2).
- **Dashboard to review and publish**: edit, live counter, “Publish on X ↗”, “I already posted it”, “Discard”, “Save”, “Copy” and “Reopen in X ↗”.
- **History and activity log**: last 200 drafts and last 500 log entries.
- **Optional Telegram notifications** with “Publish on X ↗” and “Open dashboard” buttons.
- **Bilingual ES/EN and light/dark theme**, with browser language detection and an ES/EN selector.
- **Exponential backoff retries** on transient feed errors (429/5xx).
- **Self-hosted and lightweight**: a single process with Waitress and SQLite in WAL mode; Docker Compose or plain Python.

## Requirements

- **Docker:** Docker Engine and the `docker compose` plugin (recommended option on Linux).
- **Python:** Python 3.11 or higher (tested with 3.12).
- **HTTPS (optional):** if you are going to use it from outside your home, a reverse proxy (Caddy, Nginx, Traefik…) that terminates TLS.
- A modern browser to use the dashboard.

## Installation

### Option A: Docker Compose (recommended on Linux)

Requirements: Docker Engine and the `docker compose` plugin.

```bash
cp .env.example .env
# Edit .env and set your own password in PUBLICARX_PASSWORD
nano .env

docker compose up -d --build
docker compose logs -f
```

- The app listens on `http://127.0.0.1:8080` on the host machine (local only, not exposed to the Internet).
- Data (SQLite database, session key and generated password if you did not set one) is stored in the `publicarx_data` volume, mounted at `/data` in the container.
- Check the status with `docker compose ps` (the container has a `healthcheck` against `/healthz`).
- To update: `git pull`/copy the new files and run `docker compose up -d --build`.

To use a host directory instead of the named volume, replace the volume line with `- ./data:/data` and give permissions to the container user (`sudo mkdir -p data && sudo chown 10001:10001 data`).

### Option B: Directly with Python (Windows, Linux or macOS)

Requirements: Python 3.11 or higher (tested with 3.12).

```powershell
# Windows (PowerShell)
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:PUBLICARX_PASSWORD = "my-long-password"
python run.py
```

```bash
# Linux / macOS
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export PUBLICARX_PASSWORD="my-long-password"
python run.py
```

Open `http://127.0.0.1:8080` (or `http://localhost:8080`).

If you do not set `PUBLICARX_PASSWORD`, the app generates a random password on first start and saves it in `data/initial_password.txt` (`600` permissions on Linux/macOS). It also generates `data/.secret_key` to sign the session cookie if you do not set `PUBLICARX_SECRET_KEY`. **Do not lose that file**: changing it signs out all sessions.

`run.py` starts [Waitress](https://docs.pylonsproject.org/projects/waitress/) as the WSGI server and runs the watcher in a thread of the same process. It is a single lightweight process with SQLite in WAL mode.

### Putting it behind HTTPS (if you are going to use it outside your home)

Sparrow does not include TLS. The usual setup is to put it behind a reverse proxy (Caddy, Nginx, Traefik) that terminates HTTPS and forwards to `127.0.0.1:8080`. Example `Caddyfile`:

```caddyfile
sparrow.example.com {
    reverse_proxy 127.0.0.1:8080
}
```

In that case add to `.env`:

```dotenv
PUBLICARX_BASE_URL=https://sparrow.example.com
PUBLICARX_SECURE_COOKIES=1
```

`PUBLICARX_BASE_URL` is used for the “Open dashboard” button in Telegram; `PUBLICARX_SECURE_COOKIES=1` marks the session cookie as `Secure`.

## Usage

### Add your blog (RSS/Atom)

1. Go to **Sources → Add source**.
2. Choose **RSS or Atom feed**, enter a name (e.g. “My blog”) and the feed URL:
   - WordPress: usually `https://your-blog.example/feed/`
   - Ghost: `https://your-blog.example/rss/`
   - Substack: `https://your-substack.substack.com/feed`
   - Blogger: `https://your-blog.blogspot.com/feeds/posts/default?alt=rss`
   - Any website with `<link rel="alternate" type="application/rss+xml">` in its `<head>`.
3. Leave the template empty to use the default (`📰 {title}\n\n{summary}\n\n{link}`) or write your own.
4. Click **Add source**. The first check (a few seconds later) records the current entries as the baseline.

### Add your YouTube channel

Sparrow uses YouTube's public feed (`youtube.com/feeds/videos.xml`), which **requires no API key** and returns the channel's latest ~15 entries. In the source field you can paste:

- The handle: `@mychannel`
- The channel URL: `https://www.youtube.com/@mychannel` (or `/@mychannel/videos`)
- The URL with ID: `https://www.youtube.com/channel/UC…`
- Or the ID itself `UC…`

If you paste the handle or a URL with `@`, Sparrow reads the channel's public page to get the `UC…` ID and builds the feed URL. If YouTube does not let it resolve it (for example, due to a consent block from your server), paste the URL with `/channel/UC…` or the ID directly; you can find it in your channel's source code.

**Include Shorts**: by default the box is checked and the channel's normal feed is used (`?channel_id=UC…`), which includes videos and Shorts. If unchecked, the long-form video feed is used (`?playlist_id=UULF…`, replacing `UC` with `UULF` in the ID). To change this option later, delete the source and create it again.

### Templates

Each source has its own template. Available fields:

| Field | Content |
|---|---|
| `{title}` | Title of the entry or video. |
| `{link}` | Permalink. |
| `{summary}` | Summary (RSS/Atom) or video description (YouTube), without HTML and up to 600 characters. |
| `{author}` | Author or channel name if the feed includes it. |
| `{published}` | Publication date in `YYYY-MM-DD` format (UTC). |
| `{source}` | The name you gave the source in Sparrow. |

Default templates:

- RSS/Atom: `📰 {title}\n\n{summary}\n\n{link}`
- YouTube: `🎬 {title}\n\n{summary}\n\n{link}`

You can use real newlines in the text area and double braces `{{` `}}` if you need a literal brace. Examples:

```text
New on the blog: {title} — {link}
```

```text
🎬 {title}

{summary}

{link}
```

**280-character limit.** The counter uses the same estimate as the server: `http(s)://…` links count as 23 characters (as `t.co` does), emojis and CJK characters count 2 and the rest 1. If the text exceeds the limit when the template is applied:

1. `{title}` is trimmed with “…” while keeping the rest intact.
2. If it still does not fit (because the full summary takes too much space), the whole title is kept and `{summary}` is trimmed.
3. If both are huge, the space is shared between them.
4. The link is never trimmed. If the template's fixed text (without title or summary) already exceeds 280, the draft is created with that minimum text and the counter warns you in red so you can edit it by hand.

The template is validated on save: only the fields above are allowed, without formats or conversions. If you change a source's template, it applies to drafts created from that moment on; pending drafts keep their text.

### Review and publish

- The **Drafts** dashboard shows pending and opened-in-X drafts. The number in the header indicates how many there are.
- The **moon/sun** button in the header switches between **light and dark theme**. The preference is saved in the browser; if you never press it, the system theme is used.
- The interface is available in **Spanish and English**. On entry the browser or system language is detected; you can change it at any time with the **ES/EN** selector in the header. Your choice is remembered in a cookie and is also used for Telegram notifications and the activity log.
- You can also set the initial language with `PUBLICARX_LANGUAGE=es` or `PUBLICARX_LANGUAGE=en`.
- Edit the text if you want; the counter updates live and the buttons that open/publish are disabled if you exceed 280 (although the server also validates it every time).
- **“Publish on X ↗”** saves the text, checks that it fits, marks the draft as opened and redirects to X's official composer. There click **“Post”**; Sparrow cannot know whether you did, so when you return click **“I already posted it”** to archive it. If you decide not to publish it, click **“Discard”**.
- The **“I already posted it”** button always appears, also on **Pending** drafts: use it if you published from the “Publish on X ↗” button in the Telegram notification or by copying the text by hand. The Telegram notification opens the X composer directly without going through the dashboard, so the draft stays `pending` until you confirm it.
- If you closed X without publishing, the draft remains as **“Opened in X · confirm”** with the **Reopen in X ↗**, **I already posted it** and **Discard** options.
- **Test source** reads the feed immediately and creates a draft with its latest entry (the rest are recorded as the baseline so they do not appear later). If that entry already had a draft, it is not duplicated. It is the quickest way to check that the template and feed work.
- **Check now** brings the next check forward to the watcher (it runs in a few seconds; reload the page).
- Paused sources are not checked and do not generate drafts.

### History and log

- **History** shows the last 200 published or discarded drafts, with their text and the **Back to draft** button (they return to `pending`; if the entry is still in the feed, it is not duplicated because it is deduplicated by entry identifier).
- Below is the **activity log** (last 500 entries): baseline, drafts created, feed errors, manual tests, composer openings, confirmed publications, etc. It is shown in the configured time zone.

## Configuration

Environment variables:

| Variable | Default | Description |
|---|---|---|
| `PUBLICARX_PASSWORD` | *(generated)* | Administration password for the interface. If empty, it is generated and saved in `DATA_DIR/initial_password.txt`. |
| `PUBLICARX_SECRET_KEY` | *(generated)* | Key to sign the session cookie. If empty, it is generated in `DATA_DIR/.secret_key`. |
| `PUBLICARX_DATA_DIR` | `./data` (`/data` in Docker) | Data directory (SQLite, key, initial password). |
| `PUBLICARX_HOST` | `127.0.0.1` (`0.0.0.0` in Docker) | Waitress listen interface. Use `127.0.0.1` if there is no proxy in front; inside the container `0.0.0.0` is required. |
| `PUBLICARX_PORT` | `8080` | Listen port. |
| `PUBLICARX_BASE_URL` | empty | Public URL of the app (no trailing slash), used in Telegram notifications. |
| `PUBLICARX_TIMEZONE` | `UTC` | Time zone for displaying dates in the interface (e.g. `Europe/Madrid`, `America/Bogota`). Everything is stored in UTC in the database. |
| `PUBLICARX_LANGUAGE` | `es` | Initial language for the worker, Telegram notifications and activity log (`es` or `en`). The interface language is detected from the browser or chosen with the ES/EN selector. |
| `PUBLICARX_SECURE_COOKIES` | `0` | Set it to `1` if you serve the app behind HTTPS. |
| `PUBLICARX_FEED_TIMEOUT` | `20` | Timeout in seconds per feed request. |
| `PUBLICARX_MAX_FEED_BYTES` | `2097152` (2 MB) | Maximum accepted feed size. |
| `TELEGRAM_BOT_TOKEN` | empty | Optional: Telegram bot token for new draft notifications. |
| `TELEGRAM_CHAT_ID` | empty | Optional: your chat_id (or a group's) to receive the notification. |

In Docker Compose these variables are read from the `.env` file (`env_file: .env`).

### Optional Telegram notifications

Sparrow can notify you when it creates new drafts:

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy the token.
2. Start a conversation with your bot and get your `chat_id` (for example with [@userinfobot](https://t.me/userinfobot) or the `getUpdates` method).
3. Fill in `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env` and restart.

Each notification includes a **“Publish on X ↗”** button that opens the official composer with the text already filled in (it is an `x.com/intent/post` link, not an action that changes anything in your account or in the app) and, if you set `PUBLICARX_BASE_URL`, another **“Open dashboard”** button. If Telegram fails, the draft is still created and the failure is only written to the log. At most 5 notifications are sent per check.

## Privacy and security

- **No X credentials**: there are no X keys, tokens, browser cookies or passwords anywhere. No third-party services are used for publishing either.
- **Password-protected access** with a signed session (`HttpOnly`, `SameSite=Lax` cookie, and `Secure` if you enable it). POST requests are protected with a CSRF token; state-changing routes only accept POST (never GET links that could be prefetched).
- **Login attempt limit**: 10 failures per IP in 10 minutes (the counter lives in process memory; it resets when the app restarts).
- **Security headers**: CSP without inline scripts (`script-src 'self'`), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Cache-Control: no-store`.
- **Everything stays on your server**: drafts, history and the log live in `DATA_DIR/publicarx.db` (SQLite). Feed HTML is cleaned before saving titles and summaries; templates are not evaluated as code, they only substitute allowed fields.
- **Thumbnails**: draft images are not downloaded or uploaded; only the thumbnail URL from the feed is shown, with `referrerpolicy="no-referrer"`.
- **Limitations to keep in mind**:
  - It is a tool for **a single person** (one password, no multiple accounts). Do not expose it directly to the Internet without HTTPS and a strong password.
  - Sparrow does not publish for you: the final step of clicking “Post” on X is manual and cannot be automated without the paid API.
  - YouTube's feed only includes the latest ~15 entries and may fail intermittently (503/404); the watcher retries with increasing backoff.
  - The character counter is a faithful estimate of X's rules (links = 23, CJK/emoji = 2), but X may apply its own nuances (for example with certain domains); if X's composer warns you that you exceed the limit, trim the text on the dashboard.
  - YouTube's feed does not reliably include Shorts if the channel does not publish them in the general feed; the “Include Shorts” option only chooses between `channel_id` and `playlist_id=UULF…`.

## Backup and maintenance

- **Docker (named volume)**: with the app stopped the backup is consistent (SQLite in WAL mode):
  ```bash
  docker compose stop
  docker volume ls                      # find the volume, e.g. publicarx_publicarx_data
  docker run --rm -v publicarx_publicarx_data:/data:ro -v "$PWD":/backup alpine cp -a /data /backup/data-backup
  docker compose start
  ```
  To restore, with the service stopped, copy the contents of `data-backup` back to the volume (or mount that folder again).
- **Direct installation**: stop the app and copy the `data/` folder (it contains `publicarx.db`, `.secret_key` and `initial_password.txt` if it was generated).
- The database uses SQLite in WAL mode (`publicarx.db`, `publicarx.db-wal`, `publicarx.db-shm`): always copy the whole folder with the app stopped.
- To start from scratch: delete the volume or the `data/` folder and restart.

## Troubleshooting

| Symptom | Probable cause and fix |
|---|---|
| “Could not read the feed: The server responded with HTTP 403/404…” | The feed URL is not the right one or the server blocks automated clients. Check the URL in the browser; on WordPress try `/feed/`, on Ghost `/rss/`. |
| “The content does not look like a valid RSS or Atom feed” | The URL returns HTML (e.g. a home page or a captcha) instead of XML. Use the exact feed URL. |
| YouTube responds HTTP 503/404 intermittently | This is common with YouTube's public feed. Sparrow retries it in the same request (up to 3 attempts) and then with increasing backoff. Press “Test source” or “Check now” again after a few minutes. |
| “Could not find the channel ID for @handle” | YouTube may have shown a consent page or a different structure. Paste the full URL with `/channel/UC…` or the `UC…` ID (you can find it in the channel's source code by searching for `channel_id`). |
| No drafts appear from my blog | The first check only records the baseline. Publish a new entry (or press **Test source** to force a draft from the latest one). Check the activity log for errors. |
| The “Publish on X” button is disabled | The text exceeds 280 characters (counter in red). Trim it or press “Save” and edit until it drops below 280. |
| No Telegram notifications arrive | Check `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`, that you have started a conversation with the bot, and the container logs. |
| I lost the password | If the app generated it, it is in `DATA_DIR/initial_password.txt`. If you set it in `.env`, change it there and restart. |
| “Too many failed attempts” when signing in | Wait a few minutes. The limit is 10 failures per IP every 10 minutes (in memory). |

## Development

### Tests

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q
```

The suite (177 tests) covers: text composition and trimming with the X limit, reading RSS/Atom and the YouTube feed, retries and size validation, baseline, draft creation and deduplication, exponential backoff, the watcher thread, Telegram notifications (simulated), authentication, CSRF, login attempt limit, validations, all draft and source routes, and the bilingual interface (browser language detection, ES/EN selector and English messages). The tests do not need a network: HTTP calls are simulated with `httpx.MockTransport` or monkeypatch.

### Project structure

```text
publicarx/
  __init__.py      Flask app factory, security headers, template filters
  config.py        Configuration from environment variables
  db.py            SQLite schema (WAL), per-request connection and activity log
  feeds.py         Conditional feed download, RSS/Atom and YouTube parsing, channel resolution
  posting.py       Templates, 280-character counter, trimming and X composer URL
  i18n.py          Spanish/English translations, language detection and interface strings
  worker.py        Watcher thread: baseline, new drafts, retries with exponential backoff
  notify.py        Optional Telegram notifications
  routes.py        Web routes (login, drafts, sources, history, language) and CSRF
  templates/       Jinja2 templates (dashboard, sources, history, login, errors)
  static/          Minimal CSS and JS, no CDN or external dependencies
run.py             Waitress + worker startup
tests/             pytest suite
Dockerfile, docker-compose.yml, .env.example
requirements.txt, requirements-dev.txt
```

### Endpoints

| Method | Route | Description |
|---|---|---|
| GET | `/login` | Sign-in form. |
| POST | `/login` | Sign in (CSRF + attempt limit). |
| POST | `/logout` | Sign out. |
| GET | `/language/<lang>` | Change the interface language (`es` or `en`); saves the cookie and the preference. |
| GET | `/` | Dashboard of pending/opened drafts. |
| POST | `/drafts/<id>` | Save the draft text. |
| POST | `/drafts/<id>/open` | Validate, mark as opened and redirect (303) to the X composer. |
| POST | `/drafts/<id>/published` | Mark as published. |
| POST | `/drafts/<id>/discard` | Discard the draft. |
| POST | `/drafts/<id>/restore` | Restore a published/discarded draft to the queue. |
| GET | `/history` | Published, discarded and activity log. |
| GET | `/sources` | Source list. |
| GET/POST | `/sources/new` | Add an RSS or YouTube source. |
| GET/POST | `/sources/<id>/edit` | Edit name and template. |
| POST | `/sources/<id>/check` | Schedule an immediate check. |
| POST | `/sources/<id>/test` | Create a draft now from the latest entry. |
| POST | `/sources/<id>/toggle` | Pause or resume. |
| POST | `/sources/<id>/delete` | Delete the source (and its drafts). |
| GET | `/healthz` | Service health (no authentication). |

## License

MIT © 2026 Jose Angel (WaPeR). See [LICENSE](LICENSE).
