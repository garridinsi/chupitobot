FROM python:3.13-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.12.5 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project --no-dev

COPY src ./src
COPY migrations ./migrations
COPY alembic.ini ./
COPY README.md ./
RUN uv sync --frozen --no-dev


FROM python:3.13-slim

RUN useradd --system --uid 10001 chupito \
 && mkdir -p /data \
 && chown chupito:chupito /data

COPY --from=builder --chown=chupito:chupito /app /app
COPY --chown=chupito:chupito docker-entrypoint.sh /app/docker-entrypoint.sh
RUN chmod +x /app/docker-entrypoint.sh

WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    DATABASE_URL="sqlite+aiosqlite:////data/chupitobot.db"

USER chupito
VOLUME ["/data"]

# El latido lo escribe un job que antes ha llamado a getMe: si el fichero está fresco,
# el bucle de eventos y la conexión con Telegram están vivos. Comprobar solo que el proceso
# existe no distingue un bot sano de uno colgado.
HEALTHCHECK --interval=60s --timeout=5s --start-period=45s --retries=3 \
  CMD python -c "import pathlib,time,sys; p=pathlib.Path('/tmp/chupitobot-heartbeat'); sys.exit(0 if p.exists() and time.time()-p.stat().st_mtime < 120 else 1)"

ENTRYPOINT ["/app/docker-entrypoint.sh"]
