FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LLM_MODE=replay \
    API_BASE_URL=http://127.0.0.1:8000 \
    LANGFUSE_TRACING_ENABLED=false \
    MCP_ALLOW_APPROVALS=false \
    PORT=7860

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

COPY pyproject.toml README.md requirements.lock alembic.ini ./
COPY migrations ./migrations
COPY src ./src
COPY scripts ./scripts
COPY assets ./assets
COPY tests/fixtures/llm_cache ./tests/fixtures/llm_cache
COPY docker/entrypoint.sh ./docker/entrypoint.sh
COPY .streamlit ./.streamlit

RUN uv venv --python 3.13 .venv \
    && uv pip sync --python .venv/bin/python requirements.lock \
    && uv pip install --python .venv/bin/python -e . --no-deps \
    && .venv/bin/python -m scripts.generate_invoices --count 300 --seed 42 --out corpus \
    && chmod +x /app/docker/entrypoint.sh \
    && useradd --create-home --uid 1000 appuser \
    && mkdir -p /app/uploads \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 7860

ENTRYPOINT ["/app/docker/entrypoint.sh"]
