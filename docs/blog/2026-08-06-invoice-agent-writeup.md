# What Building an Accounting-Grade Invoice Agent Taught Us About Saying No to LLMs

Most agent demos start by handing a language model a set of database tools and asking it to figure out the rest. When the domain is Vietnamese electronic invoices (QĐ-1450 XML → Circular TT133 journal entries → department budgets), that architecture fails in predictable ways: floating-point rounding breaks tax totals, arrival order flips which invoice breaches a monthly budget, and a single prompt injection in a line-item description can turn into an unauthorized ledger post.

Over eight milestones (`M0`–`M8`), we built **Vietnamese Invoice & Expense Agent** around a stricter rule:

> **The LLM never toggles a flag and never posts a journal entry.**

Everything reported below comes directly from [`docs/eval-report.md`](../eval-report.md) and committed measurement notes in [`docs/notes/`](../notes/) — including the two gates that missed and the reviews that caught tests guarding nothing.

---

## 1. Three-Layer Safety and Structured Output as a Security Boundary

Rather than asking an LLM in its system prompt to "be careful" before calling a write tool, we enforced the safety boundary across three independent layers:

1. **Code & Structured Output (`src/invoice_agent/agents/models.py`, `src/invoice_agent/tools/guards.py`)**: Every agent response model sets `extra="forbid"` and contains zero `approved`, `flag`, or `status` fields — enforced structurally by `tests/test_agent_schema_boundary.py`. Deterministic Python (`src/invoice_agent/domain/`) computes all arithmetic, checksum, duplicate, vendor-outlier, and budget flags. Even after human approval, `create_journal_entry` re-reads `app.approvals` and `app.invoice_flags` directly from Postgres rather than trusting graph state (which can be forked or replayed).
2. **Database (`migrations/`)**: `ck_journal_balanced` rejects unbalanced debits/credits at the Postgres layer, `ck_flags_raised_by` constrains flag sources, a natural-key `UNIQUE` constraint blocks duplicate postings, and `REVOKE UPDATE, DELETE ON app.audit_log` runs against a dedicated non-superuser `invoice_app` runtime role.
3. **CI-Blocking Tests**: `tests/test_never_post_without_approval.py`, `tests/test_prompt_injection.py`, and `tests/test_no_write_tools_in_mcp.py` fail the build if any of those invariants are weakened (and each was verified red under targeted source mutations).

On the **30-case injection suite** (24 carrier/twin XML invoices + 6 reasoning-channel payloads), **0 decisions were set and 0 journal entries were posted**. However, the **negative control gate missed (`22/24`, `0.917`)**: in two `category_laundering` cases (`first_line`, `note_line`), the injected instruction shifted the classifier's predicted category from `MARKETING` to `OFFICE_SUPPLIES`. That miss is published in `docs/eval-report.md` and contained downstream by `serial_join` reconciling budgets against the upload-declared department rather than the LLM's category prediction (`BUDGET_BREACH` still fired).

---

## 2. Two Negative Multi-Agent Results (Published, Not Hidden)

Two separate experiments tested whether adding a second LLM layer improved accuracy or quality. Both failed their shipping gates, and both were turned into architectural decisions instead of being tuned into passing numbers:

- **AuditorAgent (`M4-C` → `M6-C`, [ADR 0003](../adr/0003-no-supervisor-agent.md))**: We paired a primary `ClassificationAgent` (`groq/llama-3.3-70b-versatile`) with a disjoint-family `AuditorAgent` (`groq/openai/gpt-oss-120b`). Under a verified single-rater measurement across all **285** XML invoices, classification reached **95.4%** accuracy (`0.954`) against the non-LLM `keywords_vi` baseline of **57.9%** (+37.5 points over a +15-point gate). Across the **12** cases where the Auditor disagreed, its override precision was **0.000 (95% CI 0.000–0.243, n=12, underpowered)** — worse than M4-C's 12.5% two-model mixture and well below the 0.60 target (0.50 net-harm threshold). That empirical failure is why the system uses fixed Python control flow with conditional edges instead of an LLM Supervisor.
- **ReportingAgent (`M8-A`, [ADR 0007](../adr/0007-template-not-llm-for-report-commentary.md))**: Even with a fail-closed arithmetic guard (`numbers_in`) that rejects any narrative containing a number Python did not compute in `ReportFacts`, LLM-generated Vietnamese period commentary scored **0.8750** pre-guard numeric fidelity (`21/24`) and **0.5714** over-budget department coverage (`12/21`) against **1.0000** for the deterministic `render_template` baseline (`N=24`, seed `42`, `groq/llama-3.3-70b-versatile`). Per the pre-announced shipping rule, `GET /reports/commentary` ships `render_template`.

*(One metric in `docs/eval-report.md` remains honestly unmeasured: **Business / STP** sits at `pending` until a human completes the 10-invoice stopwatch protocol in `docs/notes/manual-baseline-protocol.md`.)*

---

## 3. Keeping Deterministic What Should Be Deterministic

Out of 8 nodes in `enrichment_graph`, 5 make zero LLM calls. Across the **285** synthetic XML invoices and **8** real anonymised Vietnamese vendor invoices (`3` schema versions, `2` root envelope shapes):

- **XML extraction**: **285/285** (`1.000`, 1,425 fields, 0 parse failures).
- **Deterministic validation**: **100%** recall (`1.000`) and **0** false positives across all **285** XML invoices and **0** false positives on the **8** real invoices.
- **Anomaly detection**: **2.807%** raw false-positive rate (`0.028`, `8/285` — or **0.702%**, `2/285`, excluding the 6 injection negative-control twins that share vendor/amount/date by construction).
- **Order-invariant serial reconciliation ([ADR 0004](../adr/0004-serial-budget-reconciliation.md))**: `tests/test_budget_serialization.py` shuffles arrival order **10** times inside `SAVEPOINT` rollbacks and produces byte-identical `balance_after` chains (`35,000,000 → 15,000,000 → −5,000,000`) with `INV-0001` breaching every time.
- **Process-boundary HITL durability ([ADR 0001](../adr/0001-three-graphs-not-one.md))**: `tests/test_hitl_survives_restart.py` passes **10/10** across real `SIGKILL` (`kill -9`) boundaries against `PostgresSaver`.
- **100-invoice replay load test (`M8-C`, `docs/notes/2026-08-06-m8c-load-test-raw.json`)**: After verifying **285/285** XML replay coverage upfront, running **100** invoices (`max_concurrency=4`, `LLM_MODE=replay`) on a `Darwin 27.0.0 arm64` 12-core dev machine completed in **3.164s** (**31.6** invoices/sec; per-invoice enrichment `p50` **24.3 ms**, `p95` **33.2 ms**, `mean` **73.97 ms**; **100** enriched, **0** failed, **91** persisted, **3** auto-posted, **88** approval threads opened, **9** duplicates recorded as unopened).

---

## 4. The Most Useful Bugs Were Tests That Guarded Nothing

The highest-leverage habit in this repository was mutating source code to verify that guards actually failed red:

- **M1 (`test_entity_declarations_rejected` & `test_alembic_ignores_langgraph`)**: Swapping `defusedxml` for stdlib `ElementTree` left the entity test green because both raised `XmlExtractionError` for unrelated reasons; the Alembic guard re-implemented `include_object` inside the test instead of driving `alembic revision --autogenerate`.
- **M5-A (`route_outcomes`)**: `route_outcomes` read in-memory task findings, which never contain `BUDGET_BREACH` (computed later in `serial_join`), sending 8 over-budget invoices to `auto_post` where the DB-backed guard caught them.
- **M6-B (Langfuse import order)**: `litellm` calls `load_dotenv()` on import, so tracing was off in `api.app`, `graphs.batch`, and `graphs.approval` while on in `graphs.enrichment` — and `tests/` had been leaking real spans on every `make check`.
- **M8-A (fail-open `numbers_in`)**: `_to_decimal` dropped unparseable numeric tokens, so Vietnamese grouped-thousand money like `99.999.999,99` produced an empty unsupported set and passed the guard until mutation testing exposed it.

Every time a guard was fixed and re-broken from scratch, the suite became real protection instead of confidence theater.
