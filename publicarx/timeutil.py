"""Utilidades de fecha y hora (todo se guarda en UTC, ISO 8601)."""
from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def to_iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def now_iso() -> str:
    return to_iso(utcnow())


def parse_iso(value) -> datetime | None:
    """Interpreta una fecha ISO 8601 y la devuelve siempre en UTC."""
    if not value:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def resolve_timezone(name: str) -> tuple[ZoneInfo, str]:
    """Devuelve (zona, nombre) o UTC si el nombre no es válido."""
    try:
        return ZoneInfo(name), name
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        return ZoneInfo("UTC"), "UTC"


def localtime(value, tz_name: str = "UTC", fmt: str = "%d/%m/%Y %H:%M") -> str:
    dt = parse_iso(value)
    if dt is None:
        return "—"
    try:
        tz = ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        tz = ZoneInfo("UTC")
    return dt.astimezone(tz).strftime(fmt)
