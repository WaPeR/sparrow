"""Avisos opcionales por Telegram cuando se crea un borrador nuevo."""
from __future__ import annotations

import httpx
from flask import current_app

from . import posting
from .i18n import t


def build_draft_message(item: dict) -> str:
    source_name = item.get("source_name") or t("Fuente")
    return t(
        "🆕 Nuevo borrador para X · {source}\n\n{text}",
        source=source_name,
        text=item.get("post_text") or "",
    )


def build_keyboard(item: dict, base_url: str = "") -> dict:
    buttons = [
        [{"text": t("Publicar en X ↗"), "url": posting.intent_url(item.get("post_text") or "")}]
    ]
    if base_url:
        buttons.append([{"text": t("Abrir panel"), "url": base_url.rstrip("/") + "/"}])
    return {"inline_keyboard": buttons}


def notify_new_drafts(items: list[dict]) -> None:
    """Envía un mensaje por borrador si Telegram está configurado. Nunca lanza excepción."""
    if not items:
        return
    cfg = current_app.config
    token = (cfg.get("TELEGRAM_BOT_TOKEN") or "").strip()
    chat_id = (cfg.get("TELEGRAM_CHAT_ID") or "").strip()
    if not token or not chat_id:
        return
    base_url = (cfg.get("BASE_URL") or "").strip()
    for item in items[:5]:
        payload = {
            "chat_id": chat_id,
            "text": build_draft_message(item),
            "disable_web_page_preview": True,
            "reply_markup": build_keyboard(item, base_url),
        }
        try:
            response = httpx.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json=payload,
                timeout=10.0,
            )
            if response.status_code >= 400:
                current_app.logger.warning(
                    "Telegram respondió HTTP %s al notificar un borrador", response.status_code
                )
        except httpx.HTTPError as exc:
            current_app.logger.warning("No se pudo notificar por Telegram: %s", exc)
