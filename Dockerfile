FROM caddy:2.10-alpine

ENV XDG_CONFIG_HOME=/tmp \
    XDG_DATA_HOME=/tmp

COPY Caddyfile /etc/caddy/Caddyfile
COPY index.html style.css app.js favicon.ico photos.json /srv/

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD wget -q -O /dev/null http://127.0.0.1:8080/ || exit 1
