FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CLIP_VAULT_DB_PATH=/data/clips.db \
    CLIP_VAULT_WEB_HOST=0.0.0.0 \
    CLIP_VAULT_WEB_PORT=8765

COPY --from=ghcr.io/astral-sh/uv:0.6 /uv /uvx /bin/

WORKDIR /app

COPY pyproject.toml README.md LICENSE ./
COPY src ./src

RUN uv sync --no-dev --no-editable

VOLUME ["/data"]
EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/health')"

CMD ["uv", "run", "--no-sync", "clip-mgr", "serve", "--host", "0.0.0.0", "--port", "8765"]
