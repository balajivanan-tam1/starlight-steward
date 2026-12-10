# syntax=docker/dockerfile:1.7
# Multi-stage, non-root production Dockerfile for Starlight Steward (Cloud Run & Agent Runtime)

# ---------------------------------------------------------------------------
# Stage 1: Hermetic Dependency Builder (uv)
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

RUN pip install --no-cache-dir uv==0.9.18

WORKDIR /app

COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY starlight_steward ./starlight_steward
COPY schemas ./schemas
COPY CONSTITUTION.md ./
RUN uv sync --frozen --no-dev

# ---------------------------------------------------------------------------
# Stage 2: Minimal Non-Root Runtime Image
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" \
    PORT=8080

RUN groupadd --gid 10001 observatory \
    && useradd --uid 10001 --gid observatory --shell /usr/sbin/nologin --create-home observatory

WORKDIR /app

COPY --from=builder --chown=observatory:observatory /app/.venv /app/.venv
COPY --from=builder --chown=observatory:observatory /app/starlight_steward /app/starlight_steward
COPY --from=builder --chown=observatory:observatory /app/schemas /app/schemas
COPY --from=builder --chown=observatory:observatory /app/CONSTITUTION.md /app/CONSTITUTION.md

RUN mkdir -p /app/data && chown -R observatory:observatory /app/data

USER observatory

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8080\")}/healthz', timeout=3)"

CMD ["sh", "-c", "uvicorn starlight_steward.a2a.server:app --host 0.0.0.0 --port ${PORT:-8080}"]
