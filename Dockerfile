FROM python:3.15-slim@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e AS builder

WORKDIR /build
COPY requirements.txt .
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir --require-hashes --only-binary=:all: -r requirements.txt \
    && rm -rf /opt/venv/lib/python*/site-packages/pip* /opt/venv/bin/pip*

FROM python:3.15-slim@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e

RUN rm -rf /usr/local/lib/python*/site-packages/pip* /usr/local/bin/pip* \
    && groupadd -g 1000 app \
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

HEALTHCHECK --interval=5m --timeout=3s --start-period=15s --retries=3 \
  CMD python -S -c "import socket; s=socket.create_connection(('127.0.0.1',8080),2); s.sendall(b'GET /healthz HTTP/1.0\r\n\r\n'); assert b'200' in s.recv(64)" || exit 1

CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8080", "--no-server-header", "--no-access-log", "--log-level", "warning"]
