# Vietnamese Invoice & Expense Agent

An accounting-grade agentic pipeline for Vietnamese e-invoices (QĐ-1450 XML / PDF fallback): deterministic XML parsing and arithmetic validation, TT133 chart-of-accounts classification, serialized department budget reconciliation, Postgres-backed human-in-the-loop (HITL) approval, and balanced journal entry posting.

## Live demo

**Live Web App:** **https://vietnamese-invoice-agent.onrender.com/** — deployed on Render Free Docker + Neon PostgreSQL (`LLM_MODE=live`) serving the built-in FastAPI web UI. *(Render's free instance spins down when idle, so the first request after inactivity may take a brief cold-start wake-up; see [deployment guide](docs/deploy-render.md) or [Run it](#run-it) locally.)*

### Web UI Preview

| Approval Queue (Hàng chờ duyệt) | Invoice Detail & HITL Decision (Chi tiết & quyết định) |
|---|---|
| ![Approval queue with Vietnamese flags and budget alerts](docs/screenshots/approval-queue.png) | ![Invoice detail, line items, Vietnamese flag explanations, and HITL decision panel](docs/screenshots/approval-detail.png) |

## The safety property, three layers

**The LLM never toggles a flag and never posts a journal entry.**

1. **Code** — Flags are computed deterministically by Python from source-of-truth DB state (`src/invoice_agent/domain/`). Every agent response model (`src/invoice_agent/agents/models.py`) enforces `extra="forbid"` with zero approval, flag, or status fields (`tests/test_agent_schema_boundary.py`) — structured output *is* the security boundary. Posting requires passing `create_journal_entry` (`src/invoice_agent/tools/guards.py`), which re-reads Postgres rather than trusting graph state.
2. **Database** — `ck_journal_balanced`, `ck_flags_severity`, `ck_flags_raised_by`, natural-key `UNIQUE`, and `REVOKE UPDATE, DELETE ON app.audit_log` enforced against the non-superuser `invoice_app` runtime role.
3. **Tests** — `tests/test_never_post_without_approval.py`, `tests/test_prompt_injection.py`, and `tests/test_no_write_tools_in_mcp.py` fail CI if any of those invariants are weakened.

## Architecture

Three independent LangGraph graphs instead of one monolith ([ADR 0001](docs/adr/0001-three-graphs-not-one.md), [ADR 0002](docs/adr/0002-alembic-langgraph-schema-isolation.md), [ADR 0004](docs/adr/0004-serial-budget-reconciliation.md)):

| Graph | Responsibility | Why separate |
|---|---|---|
| `enrichment_graph` | Single invoice: parse → validate → vision retry → classify → audit → signals | 5/8 nodes make zero LLM calls; read-only fan-out unit |
| `batch_graph` | `Send` fan-out across N invoices + canonical serial budget join | Deterministic `(issue_date, invoice_series, invoice_number)` order prevents budget races |
| `approval_graph` | HITL: `suggest` → `interrupt()` → `post_entry` / `reject` → `learn` | Parks human waits on independent threads so batches finish without blocking |

![Overview architecture](docs/diagrams/overview_architecture.png)

## Results

Measured numbers copied directly from [`docs/eval-report.md`](docs/eval-report.md) — wins and misses published together:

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

## The 7 GĐ5 skills map

| Skill | Implementation in this repo |
|---|---|
| **ReAct & Tool Use** | Structured-output retry loop & schema validation feedback (`src/invoice_agent/llm/structured.py`, `src/invoice_agent/extraction/vision.py`) |
| **LangGraph** | 3 graphs with conditional routing, vision retry cycle, `Send` fan-out & serial join (`src/invoice_agent/graphs/enrichment.py`, `batch.py`, `approval.py`) |
| **Memory** | Transactional vendor `(count, total, sum_sq)` accumulator & reviewer notes (`src/invoice_agent/memory/vendor_profile.py`), episodic decision history (`src/invoice_agent/db/repositories/episodic.py`) |
| **HITL** | `interrupt()` + `PostgresSaver` checkpointing in `langgraph` schema, `Command(resume=...)`, orphan recovery (`src/invoice_agent/graphs/approval.py`, `scripts/recover_pending.py`) |
| **MCP** | FastMCP server generated from `tools/registry.py` exposing 7 read tools, 1 gated write (`submit_approval_decision`), and 5 resources (`src/invoice_agent/mcp/server.py`) |
| **Multi-Agent** | Specialized non-supervisor pipeline (`ClassificationAgent`, `AuditorAgent`, `ReportingAgent` in `src/invoice_agent/agents/`) |
| **Reliability & Observability** | `<invoice_data>` fencing (`src/invoice_agent/extraction/sanitize.py`), DB-backed write guards (`src/invoice_agent/tools/guards.py`), batch/token cost caps (`src/invoice_agent/llm/budget.py`), Langfuse tracing (`src/invoice_agent/observability.py`) |

## Run it

Requires **Python 3.13**, Docker, and [uv](https://docs.astral.sh/uv/).

```bash
make install      # uv venv (Python 3.13) + pip install -e ".[dev]"
make dev          # Postgres 17 + pgvector, migrations, reference seed
make generate     # deterministic 300-invoice synthetic corpus (seed 42)
make check        # ruff + mypy (src + scripts) + pytest
make eval         # regenerate docs/eval-report.md
make api          # FastAPI + built-in Web UI (served at /)
make demo         # FastAPI + Streamlit UI (set LLM_MODE=replay for keyless demo)
```

## Deliberately not built

- **Supervisor agent** — accounting pipeline order is a business invariant, and empirical Auditor results argue against another LLM coordination layer ([ADR 0003](docs/adr/0003-no-supervisor-agent.md)).
- **Next.js UI** — stopped before its time-box; a zero-dependency built-in FastAPI web UI (public deployment) and a Streamlit HTTP-only client meet the demo requirement ([ADR 0006](docs/adr/0006-no-nextjs-streamlit-is-the-ui.md)).
- **LLM report commentary as default** — template baseline beats LLM on fidelity and coverage ([ADR 0007](docs/adr/0007-template-not-llm-for-report-commentary.md)).
- **Redis, Qdrant / pgvector, custom OCR, auth/RBAC/multi-tenant, real ERP API integration** — intentionally excluded in [roadmap §4](docs/Plan_Project_F_2026-07-25.md).

## Tiếng Việt

**Demo trực tuyến**: **https://vietnamese-invoice-agent.onrender.com/** *(Render + Neon PostgreSQL, hỗ trợ tải lên trực tiếp hóa đơn XML QĐ-1450 và PDF)*.

**Giới thiệu ngắn**: Hệ thống xử lý hóa đơn điện tử Việt Nam theo chuẩn QĐ-1450 (XML + fallback PDF bằng Vision): trích xuất & kiểm tra số học deterministic → phân loại tài khoản TT133 → đối chiếu ngân sách tuần tự → duyệt HITL lưu checkpoint Postgres → ghi bút toán cân đối Nợ/Có.

**Nguyên tắc an toàn ba lớp**: **LLM không bao giờ bật một cờ và không bao giờ post một bút toán.**
1. *Code*: Cờ do Python deterministic tính từ DB; Pydantic response model khóa `extra="forbid"` không chứa field duyệt/cờ/trạng thái; `create_journal_entry` đọc lại Postgres trước khi ghi.
2. *Database*: Ràng buộc `CHECK` bắt buộc bút toán cân đối và `REVOKE UPDATE, DELETE ON app.audit_log` trên role `invoice_app`.
3. *Test*: `tests/test_never_post_without_approval.py`, `tests/test_prompt_injection.py`, `tests/test_no_write_tools_in_mcp.py`.

**Chạy nhanh**: cài `Python 3.13`, Docker và `uv`, sau đó chạy `make install && make dev && make generate && make check`, hoặc `LLM_MODE=replay make demo` để mở API + giao diện Streamlit tiếng Việt không cần API key.
