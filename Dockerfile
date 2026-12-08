# syntax=docker/dockerfile:1

# --- Construction : dépendances + projet dans /app/.venv ---------------------
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable

# --- Exécution ---------------------------------------------------------------
FROM python:3.12-slim-bookworm
RUN useradd --create-home --uid 1000 energiezh \
    && mkdir -p /config /data && chown energiezh /data
COPY --from=build /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 ENERGIEZH_CONFIG=/config/energiezh.yaml \
    ENERGIEZH_DATA_DIR=/data
USER energiezh
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]
CMD ["energiezh"]
