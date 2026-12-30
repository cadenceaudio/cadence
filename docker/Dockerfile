# Cadence Dedicated Host — stdlib-only Python daemon (Web UI + Native Mac Companion RPC + 24/7 Scheduler)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    CADENCE_APP_SUPPORT_DIR=/data \
    CADENCE_DATA_DIR=/data/data \
    CADENCE_DAEMON_MODE=1

WORKDIR /app

# OpenSSL is used optionally for built-in self-signed LAN TLS (--web-set '{"tls": true}')
RUN apt-get update \
    && apt-get install -y --no-install-recommends openssl ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --shell /usr/sbin/nologin cadence \
    && mkdir -p /data /backups \
    && chown -R cadence:cadence /data /backups

COPY --chown=cadence:cadence VERSION cli_actions.py /app/
COPY --chown=cadence:cadence src /app/src

USER cadence
VOLUME ["/data", "/backups"]
EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python3 -c "import json, ssl, urllib.request; cfg = json.load(open('/data/web_remote.json')) if __import__('os').path.exists('/data/web_remote.json') else {}; scheme = 'https' if cfg.get('tls') else 'http'; port = int(cfg.get('port') or 8765); ctx = ssl._create_unverified_context(); urllib.request.urlopen(f'{scheme}://127.0.0.1:{port}/', timeout=3, context=ctx)" || exit 1

ENTRYPOINT ["python3", "/app/cli_actions.py", "--daemon"]
