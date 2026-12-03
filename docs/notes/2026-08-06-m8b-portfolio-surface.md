# Note — M8-B Portfolio Surface & `scripts/` Typecheck Debt

> **Date**: 2026-08-06 · **Milestone**: M8-B · **Spec**: `docs/superpowers/specs/2026-08-06-m8b-portfolio-surface-design.md`

## Deliverables

1. **`README.md` (rewritten, English + Vietnamese summary)**:
   - Replaces the eight-milestone-stale M0 README with the 9-section portfolio layout: What it is, Live demo (`PENDING (M8-C)` — no dead URL), three-layer safety property, three-graph architecture + `docs/diagrams/overview_architecture.png`, Results block (`<!-- eval-numbers:start -->`..`<!-- eval-numbers:end -->`) publishing wins, misses (`Security` 22/24, `Auditor` 0.000 CI 0.000–0.243 n=12), and `Business / STP` (`unmeasured` / `pending`), the 7 GĐ5 skills map pointing to concrete files in `src/invoice_agent/`, run instructions (`Python 3.13`, Docker, `uv`), deliberate exclusions, and a Vietnamese summary.
2. **`tests/test_readme_numbers_trace.py` (7 tests)**:
   - Mechanically extracts every standalone numeric token from `README.md` (skipping alphanumeric identifiers like `TT133`/`GĐ5`/`M8`, markdown link targets, `INV-*`, and `§*`), normalizes via `Decimal`, checks against `docs/eval-report.md` (allowing exact match or `×100` / `÷100` percentage pairs) or a 10-entry reasoned `ALLOWLIST`, and **fails closed** on unparseable numeric tokens.
   - Also asserts the Results block publishes `0.000`, `0.243`, `22/24`, `unmeasured`, and `pending`, and that `ALLOWLIST` carries no stale or unreasoned entries.
3. **ADR audit (`0001`, `0003`, `0004`)**:
   - Appended English `## Evidence, measured` sections to `docs/adr/0001-three-graphs-not-one.md`, `docs/adr/0003-no-supervisor-agent.md`, and `docs/adr/0004-serial-budget-reconciliation.md` without translating or altering existing Vietnamese prose.
4. **`docs/demo-script.md` (Vietnamese, 3 minutes)**:
   - Pre-recording setup commands (`make dev`, `make generate`, `scripts.load_gate_overspend`, `LLM_MODE=replay make demo`) and 5 timecoded shots (`0:00–0:25`, `0:25–1:10`, `1:10–2:00`, `2:00–2:35` `kill -9` + `scripts.recover_pending` money shot, `2:35–3:00` honest eval table). Screen capture and narration are for the user to record on their machine.
5. **Debt paid: `scripts/` enters `mypy` (`pyproject.toml`)**:
   - Replaced `packages = ["invoice_agent"]` under `[tool.mypy]` with `files = ["src/invoice_agent", "scripts"]`, `explicit_package_bases = true`, `namespace_packages = true` (required because `scripts/` has no `__init__.py` while `scripts/generator/` does).
   - **Exact error count measured across the 20 files in `scripts/`: 2 errors in 2 files, 0 `type: ignore` suppressions**:
     - `scripts/run_one.py:40`: `Need type annotation for "state" [var-annotated]` → annotated `state: dict[str, Any] = {`.
     - `scripts/generate_invoices.py:432`: `Unsupported operand types for * ("None" and "Decimal") [operator]` (`line.unit_price` is `Decimal | None`) → added explicit `if line.unit_price is not None else None` guard matching `vat_amount`.
   - `mypy` now checks **97 source files** cleanly in both `make check` and CI.

## Mutation Verification (`tests/test_readme_numbers_trace.py`)

Applied individually against the working tree, run with `.venv/bin/python -m pytest tests/test_readme_numbers_trace.py`, and reverted immediately:

| # | Mutation (spec §2) | Test(s) caught | Measured failure output |
|---|---|---|---|
| 1 | Change `95.4` → `96.4` in `README.md` | `test_every_readme_number_traces_to_eval_report_or_allowlist` (+ `test_guard_catches_deleted_report_row`) | `AssertionError: README.md contains numbers not traceable to docs/eval-report.md or ALLOWLIST: ['96.4']` |
| 2 | Add `"precision 0.71"` to `README.md` | `test_every_readme_number_traces_to_eval_report_or_allowlist` | `AssertionError: README.md contains numbers not traceable to docs/eval-report.md or ALLOWLIST: ['0.71']` |
| 3 | Delete the `Classification` row from `docs/eval-report.md` | `test_every_readme_number_traces_to_eval_report_or_allowlist` | `AssertionError: README.md contains numbers not traceable to docs/eval-report.md or ALLOWLIST: ['0.954', '15', '57.9', '72.9', '92', '95.4']` |
| 4 | Gut `untraced_numbers()` to `return []` | `test_guard_catches_inflated_metric`, `test_guard_catches_untraceable_claim`, `test_guard_catches_deleted_report_row`, `test_guard_fails_closed_on_unparseable_numeric_token` (4 failed) | `AssertionError: assert '96.4' in []` / `assert '0.71' in []` / `assert '95.4' in []` / `assert 'unparseable:1.2.3.4' in []` |

## Open / Carried to M8-C

- **Live demo URL**: marked `PENDING (M8-C)` in `README.md` until HF Spaces + Neon Postgres are provisioned and verified.
- **3-minute video recording**: script and commands delivered in `docs/demo-script.md`; recording itself is the user's to capture.
- **NĐ 70/2025/NĐ-CP** field check remains open from M1 and non-blocking.
- **PII git-history purge**: plan remains in M8-C scope (executed only on explicit user go-ahead).
