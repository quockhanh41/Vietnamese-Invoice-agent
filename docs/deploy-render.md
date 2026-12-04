# Deploy Guide — Render Free Web Service + Neon Postgres ($0)

> **Cost**: $0 (Render Free Docker Web Service 512 MB RAM + Neon Postgres Free Tier)  
> **UI Mode**: `WEB_UI=fastapi` (single `uvicorn` process serving the built-in HTML/CSS/JS SaaS UI at `/`, fitting cleanly inside Render Free's 512 MB limit)  
> **LLM Mode**: `LLM_MODE=live` with Groq + Gemini API keys configured as Render environment secrets

---

## 1. Neon Postgres Provisioning (Two-Role Split)

Create a free project on [neon.tech](https://neon.tech) (recommended region: AWS Singapore `ap-southeast-1`) and copy the **non-pooled direct connection string** (`NEON_OWNER_DSN`).

Then run the two-role split setup so `app.audit_log` immutability (`REVOKE UPDATE, DELETE`) is enforced against the non-superuser runtime role `invoice_app`:

```bash
export NEON_OWNER_DSN='postgresql://<neon_owner>:<password>@<neon-host>/<dbname>?sslmode=require'
export RUNTIME_PASS='<strong-random-password>'

# 1. Create schemas and shared pgvector extension
psql "$NEON_OWNER_DSN" -v ON_ERROR_STOP=1 -f scripts/init_db.sql

# 2. Run Alembic migrations (creates app.* tables + invoice_app role + REVOKE rules)
DATABASE_URL="$NEON_OWNER_DSN" .venv/bin/alembic upgrade head

# 3. Set runtime role password & schema connect grants
psql "$NEON_OWNER_DSN" -v ON_ERROR_STOP=1 -c "ALTER ROLE invoice_app WITH PASSWORD '$RUNTIME_PASS';"
psql "$NEON_OWNER_DSN" -v ON_ERROR_STOP=1 -c "GRANT USAGE ON SCHEMA app, langgraph TO invoice_app;"
```

Verify the security boundary before adding credentials to Render:

```bash
export NEON_RUNTIME_DSN="postgresql://invoice_app:${RUNTIME_PASS}@<neon-host>/<dbname>?sslmode=require"

psql "$NEON_RUNTIME_DSN" -c "SELECT COUNT(*) FROM app.departments;"
# Must FAIL with permission denied:
psql "$NEON_RUNTIME_DSN" -c "UPDATE app.audit_log SET actor = 'tamper' WHERE false;"
```

---

## 2. One-Click Blueprint Deploy on Render

1. Open [Render Blueprints](https://dashboard.render.com/blueprints) and click **New Blueprint Instance**.
2. Select repository `quockhanh41/Vietnamese-Invoice-agent` (uses [`render.yaml`](../render.yaml)).
3. Enter the four secret environment variables prompted by `sync: false`:
   - `DATABASE_URL`: `<NEON_OWNER_DSN>` (used on startup by `alembic upgrade head` and `seed_reference`)
   - `RUNTIME_DATABASE_URL`: `<NEON_RUNTIME_DSN>` (used by FastAPI runtime and LangGraph)
   - `GROQ_API_KEY`: your Groq key
   - `GEMINI_API_KEY`: your Gemini key
4. Click **Apply** and wait for the Docker build & `/health` check to turn Live.

---

## 3. Post-Deploy Smoke Check

```bash
export RENDER_URL="https://vietnamese-invoice-agent.onrender.com"

curl -fsS "${RENDER_URL}/health"
curl -fsS -I "${RENDER_URL}/"
```

Expected: `/health` returns `{"status":"ok","database":"ok"}` and `/` renders the 4-step HR/Accounting SaaS Web UI.
