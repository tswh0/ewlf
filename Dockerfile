FROM python:3.12-slim AS builder

WORKDIR /build
COPY requirements.txt .
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt

FROM python:3.12-slim

RUN groupadd -g 1000 app \
    && useradd -u 1000 -g app -s /usr/sbin/nologin -M app \
    && mkdir -p /app /data \
    && chown app:app /app /data

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
COPY --chown=app:app index.html style.css app.js drop.html favicon.ico og.png robots.txt sitemap.xml manifest.py server.py ./

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/data

USER 1000:1000
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=3s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=2)" || exit 1

CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8080", "--no-server-header", "--no-access-log", "--log-level", "warning"]
