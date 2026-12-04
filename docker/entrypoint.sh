#!/usr/bin/env bash
set -euo pipefail

export WEB_UI="${WEB_UI:-fastapi}"
export LLM_MODE="${LLM_MODE:-replay}"
export API_BASE_URL="${API_BASE_URL:-http://127.0.0.1:8000}"
export LANGFUSE_TRACING_ENABLED="${LANGFUSE_TRACING_ENABLED:-false}"
export MCP_ALLOW_APPROVALS="${MCP_ALLOW_APPROVALS:-false}"
export PORT="${PORT:-7860}"

echo "[entrypoint] Running Alembic migrations..."
.venv/bin/alembic upgrade head

echo "[entrypoint] Seeding reference data..."
.venv/bin/python -m scripts.seed_reference

echo "[entrypoint] Seeding demo dataset if empty..."
env -u LLM_MODEL_CHAIN -u AUDITOR_MODEL_CHAIN -u VISION_MODEL_CHAIN LLM_MODE=replay .venv/bin/python -m scripts.seed_demo

if [ "${WEB_UI}" = "streamlit" ]; then
    echo "[entrypoint] Starting FastAPI on 127.0.0.1:8000..."
    .venv/bin/uvicorn invoice_agent.api.app:app --host 127.0.0.1 --port 8000 &
    API_PID=$!

    cleanup() {
        kill "${API_PID}" 2>/dev/null || true
    }
    trap cleanup EXIT

    for _ in $(seq 1 30); do
        if curl -fsS "http://127.0.0.1:8000/health" >/dev/null 2>&1; then
            echo "[entrypoint] FastAPI healthy."
            break
        fi
        if ! kill -0 "${API_PID}" 2>/dev/null; then
            echo "[entrypoint] FastAPI exited unexpectedly." >&2
            exit 1
        fi
        sleep 1
    done

    if ! curl -fsS "http://127.0.0.1:8000/health" >/dev/null 2>&1; then
        echo "[entrypoint] FastAPI failed healthcheck within 30s." >&2
        exit 1
    fi

    echo "[entrypoint] Starting Streamlit on 0.0.0.0:${PORT}..."
    exec .venv/bin/streamlit run src/invoice_agent/ui/app.py \
        --server.address 0.0.0.0 \
        --server.port "${PORT}" \
        --server.headless true
fi

echo "[entrypoint] Starting FastAPI + SaaS Web UI on 0.0.0.0:${PORT}..."
exec .venv/bin/uvicorn invoice_agent.api.app:app --host 0.0.0.0 --port "${PORT}" --workers 1
