FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_DEFAULT_INDEX=https://pypi.org/simple \
    WARM_INTRO_DB=/app/data/warm-intro.db

WORKDIR /app

COPY pyproject.toml uv.lock README.md ./
COPY warm_intro ./warm_intro
COPY migrations ./migrations
COPY alembic.ini ./
COPY templates ./templates
COPY static ./static
COPY prompts ./prompts

RUN uv sync --locked --no-dev \
    && groupadd --system app \
    && useradd --system --gid app --home /app --no-create-home app \
    && mkdir -p /app/data \
    && chown -R app:app /app

ENV PATH="/app/.venv/bin:$PATH"

USER app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).read()"

CMD ["python", "-m", "warm_intro", "web", "--host", "0.0.0.0", "--port", "8000"]
