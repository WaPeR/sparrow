FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PUBLICARX_DATA_DIR=/data \
    PUBLICARX_HOST=0.0.0.0 \
    PUBLICARX_PORT=8080

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY publicarx ./publicarx
COPY run.py ./

RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin publicarx \
    && mkdir -p /data \
    && chown -R publicarx:publicarx /data /app

USER publicarx

VOLUME ["/data"]
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=3).read()" || exit 1

CMD ["python", "run.py"]
