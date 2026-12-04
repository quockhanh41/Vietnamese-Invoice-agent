# Deploy Guide — Hugging Face Spaces (Docker) + Neon Postgres

> **Milestone**: M8-C (`docs/superpowers/specs/2026-08-06-m8c-deploy-load-test-design.md`)  
> **Cost**: $0 (HF Spaces free CPU basic + Neon Postgres free tier)  
> **LLM mode**: `LLM_MODE=replay` (zero provider API keys in Space secrets)

---

## 1. Neon Postgres Provisioning (Two-Role Split)

Local Docker Compose runs `scripts/init_db.sql` automatically on first boot. **Neon does not run init hooks**, and the three-layer safety property requires the owner (`invoice` / Neon owner role) to remain separate from the non-superuser runtime role (`invoice_app`) so `REVOKE UPDATE, DELETE ON app.audit_log` cannot be bypassed.

Run the following transcript once against your Neon project's owner connection string (`NEON_OWNER_DSN` — the default role created by Neon):

```bash
export NEON_OWNER_DSN='postgresql://<neon_owner>:<password>@<neon-host>/<dbname>?sslmode=require'

# 1. Create schemas and shared pgvector extension
psql "$NEON_OWNER_DSN" -v ON_ERROR_STOP=1 -f scripts/init_db.sql

# 2. Run Alembic migrations (creates app.* tables + invoice_app role + REVOKE rules)
DATABASE_URL="$NEON_OWNER_DSN" .venv/bin/alembic upgrade head

# 3. Set a strong out-of-band password for invoice_app (migration 01 uses a local-dev default)
export RUNTIME_PASS='<strong-random-password>'
psql "$NEON_OWNER_DSN" -v ON_ERROR_STOP=1 -c \
  "ALTER ROLE invoice_app WITH PASSWORD '$RUNTIME_PASS';"

# 4. Grant database/schema connect if Neon's default owner database is not named invoice_agent
psql "$NEON_OWNER_DSN" -v ON_ERROR_STOP=1 -c \
  "GRANT USAGE ON SCHEMA app, langgraph TO invoice_app;"
```

### Verify the runtime role boundary against the live Neon DB

Build the runtime DSN using the same host/database as `NEON_OWNER_DSN`, substituting `invoice_app:$RUNTIME_PASS`:

```bash
export NEON_RUNTIME_DSN="postgresql://invoice_app:${RUNTIME_PASS}@<neon-host>/<dbname>?sslmode=require"

# Must succeed (read access)
psql "$NEON_RUNTIME_DSN" -c "SELECT COUNT(*) FROM app.departments;"

# Must FAIL with permission denied (Layer 2 of the safety property)
psql "$NEON_RUNTIME_DSN" -c "UPDATE app.audit_log SET actor = 'tamper' WHERE false;"
psql "$NEON_RUNTIME_DSN" -c "DELETE FROM app.audit_log WHERE false;"
```

### Neon Free-Tier Caveats (to verify at provisioning time)

- **Extensions & second role**: Confirm during provisioning that your Neon free-tier plan permits `CREATE EXTENSION IF NOT EXISTS vector SCHEMA public` and `CREATE ROLE invoice_app` (inside migration `ed4293988a59`). If Neon restricts either capability on your plan, stop and record it as a finding — the documented fallback in spec §1.2 is a snapshot-only Streamlit demo.
- **Idle auto-suspend**: Neon free-tier computes suspend after ~5 minutes of inactivity. The first visitor request after suspension incurs a cold wake-up delay (typically a few seconds) rather than permanent failure.

---

## 2. Hugging Face Space Configuration

Create a **Docker** Space on Hugging Face (`quockhanh41/...`), push the repository (with `Dockerfile`, `.dockerignore`, and `docker/entrypoint.sh`), and configure the following Space Secrets / Variables:

| Name | Kind | Value |
|---|---|---|
| `DATABASE_URL` | Secret | `<NEON_OWNER_DSN>` (used at boot by `alembic upgrade head` & `seed_reference`) |
| `RUNTIME_DATABASE_URL` | Secret | `<NEON_RUNTIME_DSN>` (used by FastAPI, `seed_demo`, and LangGraph) |
| `LLM_MODE` | Variable | `replay` |
| `API_BASE_URL` | Variable | `http://127.0.0.1:8000` |
| `LANGFUSE_TRACING_ENABLED` | Variable | `false` |
| `MCP_ALLOW_APPROVALS` | Variable | `false` |
| `PORT` | Variable | `7860` |

**Never set** `GROQ_API_KEY`, `GROQ_API_KEYS`, `GEMINI_API_KEY`, `GEMINI_API_KEYS`, `OPENROUTER_API_KEY`, or `OPENAI_API_KEY` as Space secrets.

---

## 3. Container Startup Behaviour

1. `docker/entrypoint.sh` runs `alembic upgrade head` (idempotent).
2. `scripts/seed_reference.py` ensures TT133 categories, departments, and monthly budgets exist.
3. `scripts/seed_demo.py` checks `SELECT COUNT(*) FROM app.invoices` and runs `scripts/load_gate_overspend.py` **only when empty**, so Space restarts preserve existing reviewer approvals and journal entries.
4. `uvicorn` starts FastAPI on loopback `127.0.0.1:8000` (not exposed outside the container).
5. `streamlit` listens on `0.0.0.0:7860`, talking to FastAPI over HTTP (`API_BASE_URL`).

---

## 4. Post-Deploy Smoke Check

Once the Space builds and enters `Running`:

```bash
export SPACE_URL="https://<hf-user>-<space-name>.hf.space"

# 1. Streamlit health endpoint
curl -fsS "${SPACE_URL}/_stcore/health"

# 2. Verify in browser:
#    - Page "Hàng chờ duyệt" lists pending MKT July-2026 invoices
#    - Page "Báo cáo" renders charts + Vietnamese template commentary
#    - Page "Tải lên hóa đơn" shows synthetic-only notice + replay sample picker
```
