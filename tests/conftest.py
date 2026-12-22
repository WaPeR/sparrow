from __future__ import annotations

import pytest

from publicarx import create_app
from tests.support import PASSWORD, login


ENV_VARS = (
    "PUBLICARX_PASSWORD",
    "PUBLICARX_SECRET_KEY",
    "PUBLICARX_BASE_URL",
    "PUBLICARX_TIMEZONE",
    "PUBLICARX_LANGUAGE",
    "PUBLICARX_SECURE_COOKIES",
    "PUBLICARX_DATA_DIR",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
)


@pytest.fixture
def app(tmp_path, monkeypatch):
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    application = create_app(
        {
            "TESTING": True,
            "DATA_DIR": str(tmp_path / "data"),
            "PASSWORD": PASSWORD,
            "SECRET_KEY": "secreto-de-pruebas",
            "TIMEZONE": "UTC",
            "BASE_URL": "",
            "TELEGRAM_BOT_TOKEN": "",
            "TELEGRAM_CHAT_ID": "",
            "SESSION_COOKIE_SECURE": False,
            "FEED_TIMEOUT": 1.0,
        }
    )
    return application


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def auth_client(client):
    response = login(client)
    assert response.status_code == 302
    return client
