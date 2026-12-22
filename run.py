"""Arranque de Sparrow: servidor WSGI (waitress) + vigilante en segundo plano."""
from __future__ import annotations

import logging
import os

from waitress import serve

from publicarx import create_app
from publicarx.worker import start_worker


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # httpx registra cada petición a nivel INFO; basta con avisos.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    app = create_app()
    start_worker(app)
    host = os.environ.get("PUBLICARX_HOST", "127.0.0.1")
    port = int(os.environ.get("PUBLICARX_PORT", "8080"))
    app.logger.info("Sparrow escuchando en http://%s:%s", host, port)
    serve(app, host=host, port=port, threads=8)


if __name__ == "__main__":
    main()
