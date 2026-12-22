"""Configuración de Sparrow (variables de entorno + valores por defecto)."""
from __future__ import annotations

import os
import secrets
from pathlib import Path


def _write_secret_file(path: Path, value: str) -> None:
    path.write_text(value + "\n", encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:  # pragma: no cover - p. ej. sistemas de archivos sin permisos POSIX
        pass


def _read_or_create(path: Path, factory) -> str:
    if path.exists():
        value = path.read_text(encoding="utf-8").strip()
        if value:
            return value
    value = factory()
    _write_secret_file(path, value)
    return value


def _as_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on", "si", "sí"}


def build_config(overrides: dict | None = None) -> dict:
    """Construye la configuración de la app a partir de variables de entorno.

    Las claves de ``overrides`` tienen prioridad sobre el entorno (útil en tests).
    """
    overrides = dict(overrides or {})

    data_dir_raw = overrides.get("DATA_DIR") or os.environ.get("PUBLICARX_DATA_DIR") or "./data"
    data_dir = Path(data_dir_raw).expanduser().resolve()
    data_dir.mkdir(parents=True, exist_ok=True)

    generated_password = False
    password = overrides.get("PASSWORD")
    if password is None:
        password = os.environ.get("PUBLICARX_PASSWORD", "")
    password = str(password)
    if not password.strip():
        password_file = data_dir / "initial_password.txt"
        existing = ""
        if password_file.exists():
            existing = password_file.read_text(encoding="utf-8").strip()
        if existing:
            password = existing
        else:
            password = secrets.token_urlsafe(12)
            _write_secret_file(password_file, password)
            generated_password = True

    secret_key = overrides.get("SECRET_KEY") or os.environ.get("PUBLICARX_SECRET_KEY") or ""
    if not secret_key:
        secret_key = _read_or_create(data_dir / ".secret_key", lambda: secrets.token_hex(32))

    def pick(key: str, env_name: str, default):
        if key in overrides and overrides[key] is not None:
            return overrides[key]
        value = os.environ.get(env_name)
        return default if value is None or value == "" else value

    return {
        "DATA_DIR": data_dir,
        "DB_PATH": data_dir / "publicarx.db",
        "PASSWORD": password,
        "GENERATED_PASSWORD": generated_password,
        "SECRET_KEY": str(secret_key),
        "BASE_URL": str(pick("BASE_URL", "PUBLICARX_BASE_URL", "")).rstrip("/"),
        "TIMEZONE": str(pick("TIMEZONE", "PUBLICARX_TIMEZONE", "UTC")).strip() or "UTC",
        "LANGUAGE": str(pick("LANGUAGE", "PUBLICARX_LANGUAGE", "es")).strip().lower() or "es",
        "SESSION_COOKIE_SECURE": _as_bool(
            pick("SESSION_COOKIE_SECURE", "PUBLICARX_SECURE_COOKIES", False)
        ),
        "TELEGRAM_BOT_TOKEN": str(
            pick("TELEGRAM_BOT_TOKEN", "TELEGRAM_BOT_TOKEN", "")
        ).strip(),
        "TELEGRAM_CHAT_ID": str(pick("TELEGRAM_CHAT_ID", "TELEGRAM_CHAT_ID", "")).strip(),
        "FEED_TIMEOUT": float(pick("FEED_TIMEOUT", "PUBLICARX_FEED_TIMEOUT", 20.0)),
        "MAX_FEED_BYTES": int(
            pick("MAX_FEED_BYTES", "PUBLICARX_MAX_FEED_BYTES", 2 * 1024 * 1024)
        ),
    }
