# Note — M8-C Deploy Bundle, 100-Invoice Load Test, Blog Post & PII Purge Plan

> **Date**: 2026-08-06 · **Milestone**: M8-C · **Spec**: `docs/superpowers/specs/2026-08-06-m8c-deploy-load-test-design.md`

## 1. HF Spaces (Docker) + Neon Postgres Deploy Bundle

- **Deliverables created**:
  - `Dockerfile` (`python:3.13-slim`, installs pinned `requirements.lock` via `uv`, builds deterministic 300-invoice corpus `--seed 42`, runs as non-root `appuser`, `LLM_MODE=replay`, `MCP_ALLOW_APPROVALS=false`, `EXPOSE 7860`).
  - `.dockerignore` (explicitly excludes `tests/fixtures/real_samples` and `tests/fixtures/real_samples*`).
  - `docker/entrypoint.sh` (runs `alembic upgrade head`, `scripts.seed_reference`, `scripts.seed_demo`, loopback `uvicorn` on `127.0.0.1:8000` with `/health` check, and `streamlit` on `0.0.0.0:7860`).
  - `scripts/seed_demo.py` (idempotent: queries `SELECT COUNT(*) FROM app.invoices` and runs `scripts.load_gate_overspend.load()` only when empty).
  - `src/invoice_agent/ui/app.py` (`page_upload` displays synthetic-only Vietnamese warning, honest `LLM_MODE=replay` disclosure, and a curated sample picker for replay-backed corpus XMLs).
  - `docs/deploy-hf-spaces.md` (full Neon two-role provisioning transcript, `REVOKE` verification SQL, Neon free-tier caveats, and HF Space secrets list).
- **Local Docker verification**:
  - `docker build -t invoice-agent-space:local .` succeeded (exit 0).
  - Image hygiene verified inside container: `tests/fixtures/real_samples` and `tests/fixtures/real_samples_pdf` absent; `corpus/manifest.jsonl` contains `300` entries (`IMAGE_CLEAN`).
  - Container boot smoke test against local Postgres (`host.docker.internal:5433`) passed: `alembic upgrade head` -> `seed_reference` -> `seed_demo` -> `GET /health` `200 OK` -> `http://127.0.0.1:17860/_stcore/health` returned `ok` (`SMOKE_OK`).
- **Pending user action**: creating the Neon Postgres project (verifying `pgvector` + second role on free tier) and creating/deploying the Hugging Face Docker Space. `README.md`'s `Live demo` section remains `PENDING (M8-C)` until the live Space answers.

---

## 2. 100-Invoice Replay Load Test

- **Script**: `scripts/load_test.py`
- **Artefact**: `docs/notes/2026-08-06-m8c-load-test-raw.json`
- **Command**: `LLM_MODE=replay LANGFUSE_TRACING_ENABLED=false .venv/bin/python -m scripts.load_test --count 100 --truncate --out docs/notes/2026-08-06-m8c-load-test-raw.json`
- **Step 0 — Replay coverage**: **285/285** XML corpus invoices covered (`coverage_missed_ids: []`), so `actual_n = 100` (not downgraded).
- **Measured on**: `Darwin 27.0.0` (`arm64`, `cpu_count = 12`, Python `3.13.5`) at `max_concurrency = 4`, `LLM_MODE = replay`:

| Metric | Measured value |
|---|---:|
| `actual_n` | **100** |
| `wall_clock_seconds` | **3.164 s** |
| `throughput_invoices_per_sec` | **31.6** invoices/sec |
| Per-invoice `p50` | **24.3 ms** |
| Per-invoice `p95` | **33.2 ms** |
| Per-invoice `min / mean / max` | `10.77 ms` / `73.97 ms` / `1267.76 ms` |
| Enriched / Failed | **100** enriched / **0** failed |
| Persisted | **91** (9 natural-key duplicates) |
| Routing (`auto` / `needs_approval` / `posted`) | **3** / **97** / **3** |
| Approval threads (`opened` / `unopened`) | **88** / **9** (the 9 unpersisted duplicates) |
| Flags raised in `serial_join` | **90** |

---

## 3. Technical Blog Post (Item 8.6)

- Created `docs/blog/2026-08-06-invoice-agent-writeup.md` using only measured numbers from `docs/eval-report.md` and `docs/notes/` (three-layer safety property, Auditor & ReportingAgent negative results, deterministic + 100-invoice load test evidence, and mutation-caught hollow tests).

---

## 4. PII Git-History Purge Plan (Spec §4 — Not Executed)

- Created `docs/notes/2026-08-06-m8c-pii-purge-plan.md` after auditing `git rev-list --objects --all` and `git log --all`:
  - **Already purged (M6-A `6afde62`)**: 6 vendor PDFs (`0` `.pdf` objects in history) and MST `0100109106`.
  - **Still reachable in 6 historical commits (`aca044c`..`ddd79d4`) and quoted in `HEAD` (`docs/Plan_Project_F_2026-07-25.md:622-624`)**: `0104093672`, `0304998358-042`, `052098014618`.
  - Exact `git filter-repo` plan is documented and stops for explicit user go-ahead (`execute` vs `decline`).

---

## 5. Remaining User Actions to Close Gate M8 Completely

1. Provision Neon Postgres + HF Space using `docs/deploy-hf-spaces.md` and update `README.md` with the live URL.
2. Decide `execute` vs `decline` on `docs/notes/2026-08-06-m8c-pii-purge-plan.md`.
3. Record the 3-minute Vietnamese demo video (`docs/demo-script.md`), capture the Claude Desktop MCP recording (`docs/mcp-claude-desktop.md`), and optionally complete the manual stopwatch baseline (`docs/notes/manual-baseline-protocol.md`).
