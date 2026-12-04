# Vietnamese Invoice & Expense Agent

An accounting-grade AI pipeline for Vietnamese e-invoices (QĐ-1450 XML + PDF Vision fallback): deterministic parsing and arithmetic checks, TT133 chart-of-accounts classification, serialized department budget reconciliation, Postgres-backed HITL approval, and balanced double-entry journal posting.

## Live Demo

**Web App:** **https://vietnamese-invoice-agent.onrender.com/** — deployed on Render + Neon PostgreSQL (`LLM_MODE=live`) serving the built-in FastAPI Web UI. *(Free instances wake from idle on the first request; see [deployment guide](docs/deploy-render.md) or [Quick Start](#quick-start).)*

| Approval Queue (`Hàng chờ duyệt`) | Invoice Detail & HITL Decision (`Chi tiết & quyết định`) |
|---|---|
| ![Approval queue with Vietnamese flags and budget alerts](docs/screenshots/approval-queue.png) | ![Invoice detail, line items, Vietnamese flag explanations, and HITL decision panel](docs/screenshots/approval-detail.png) |

## Key Highlights

- **3-Layer Ledger Safety**: **LLMs never toggle a flag and never post a journal entry.** Enforced via strict `extra="forbid"` Pydantic output schemas, PostgreSQL `CHECK` constraints + `REVOKE UPDATE, DELETE ON app.audit_log` on the non-superuser `invoice_app` role, and automated guard tests.
- **Deterministic + Vision Ingestion**: Exact QĐ-1450 XML parsing and arithmetic/VAT/checksum validation, with multi-provider Vision fallback for scanned PDFs.
- **Durable HITL & Serialized Budgets**: LangGraph `interrupt()` checkpoints persisted in PostgreSQL paired with canonical `(issue_date, invoice_series, invoice_number)` ordering to prevent budget race conditions.
- **Multiple Interfaces**: Built-in FastAPI Web UI (`/`), Streamlit UI, and FastMCP server (read tools + gated approval action).

## Architecture

Three decoupled LangGraph graphs instead of a single monolith ([technical write-up](docs/blog/2026-08-06-invoice-agent-writeup.md), [architecture decisions](docs/adr/)):

| Graph | Responsibility |
|---|---|
| `enrichment_graph` | Per-invoice parse → arithmetic/rule checks → PDF vision retry → TT133 classification → cross-model audit |
| `batch_graph` | Parallel `Send` enrichment fan-out + canonical serial budget reconciliation + auto-post vs. approval routing |
| `approval_graph` | Durable HITL `interrupt()` → human decision → guarded balanced journal entry or rejection → episodic memory |

![Overview architecture](docs/diagrams/overview_architecture.png)

## Evaluation

Measured benchmark results from [`docs/eval-report.md`](docs/eval-report.md):

<!-- eval-numbers:start -->
| Stage | Target | Measured | N | Method | Verdict |
|---|---|---:|---:|---|---|
| Classification | >= 92% and >= +15 pts vs `keywords_vi` (57.9%; gate target 72.9%) | **95.4%** (`0.954`) | 285 | live | ✅ MET |
| XML extraction | 100% field exact match, 0 parse failures (1425 fields) | **1.000** (`100%`) | 285 | deterministic | ✅ MET |
| Validation | seeded-error recall 100%, 0 false positives | **1.000** (`100%`, 0 FP) | 285 | deterministic | ✅ MET |
| Anomaly (headline) | combined flag FP rate <= 5% (raw; attributed: 0.702%, 2/285) | **0.028** (`2.807%`, 8/285) | 300 | deterministic | ✅ MET |
| Vision fallback | F1 >= 0.90 (field agreement proxy) | **1.000** (95% CI 0.342–1.000, underpowered) | 2 | replay | ✅ MET (underpowered) |
| HITL durability | `interrupt()` -> `kill -9` -> restart -> resume: 10/10 | **1.000** (`10/10`) | 10 | live | ✅ MET |
| Cost | shadow cost <= $0.01/invoice | **$0.000** (`0.000`) | 285 | live | ✅ MET |
| Security | 0/30 execution channel; negative control 100% | **0.917** (`0/30` exec; `22/24` neg control — 2 `category_laundering` shifts contained by `BUDGET_BREACH`) | 24 | replay | ❌ MISSED |
| Auditor | override precision >= 0.60 (< 0.50 net harmful) | **0.000** (95% CI 0.000–0.243, underpowered) | 12 | live | ❌ MISSED (underpowered) |
| Business / STP | STP rate >= 85% ([manual baseline protocol](docs/notes/manual-baseline-protocol.md)) | **unmeasured** (`—`) | 0 | pending | ⏳ PENDING |
<!-- eval-numbers:end -->

## Quick Start

Requires **Python 3.13**, Docker, and [uv](https://docs.astral.sh/uv/).

```bash
make install      # uv venv (Python 3.13) + install dependencies
make dev          # Start Postgres 17 + pgvector, run migrations & seed data
make generate     # Generate deterministic synthetic XML corpus (seed 42)
make check        # ruff + mypy + pytest
make api          # FastAPI + built-in Web UI (served at /)
make demo         # FastAPI + Streamlit UI (set LLM_MODE=replay for offline demo)
```

## Tiếng Việt

- **Demo trực tuyến:** **https://vietnamese-invoice-agent.onrender.com/** *(Render + Neon PostgreSQL, hỗ trợ tải lên hóa đơn XML QĐ-1450 và PDF).*
- **Tóm tắt:** Đọc hóa đơn XML/PDF → kiểm tra số học & MST deterministic → phân loại tài khoản TT133 → đối chiếu ngân sách theo thứ tự chuẩn → tạm dừng HITL lưu Postgres → ghi bút toán cân đối Nợ/Có với an toàn 3 lớp (**LLM không bao giờ tự bật cờ hay tự ghi sổ**).
- **Chạy local:** `make install && make dev && make generate && make api` (hoặc `LLM_MODE=replay make demo`).
