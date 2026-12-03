# ADR 0007 — Template Baseline Selected Over LLM for Report Commentary

**Date**: 2026-08-06 · **Status**: Accepted
**Context**: M8-A · **Related**: `docs/superpowers/specs/2026-08-06-m8a-reporting-agent-design.md` §4; `docs/notes/2026-08-06-m8a-reporting-raw.json`; `src/invoice_agent/agents/reporting.py`

## Context

M8-A built the fifth agent — `ReportingAgent` — to produce Vietnamese period commentary over financial aggregates (`/reports`). Design spec §4 established a strict, pre-announced shipping rule comparing the LLM-generated commentary against a non-LLM baseline (`render_template`):

> *The LLM ships only if `coverage_llm > coverage_template` **and** `fidelity_llm >= 0.90`. Otherwise `render_template` is the default and the model is not called.*

Per Principle 3 ("every LLM metric ships beside a non-LLM baseline") and Principle 4 ("deterministic work does not go to an LLM"), the decision to ship the LLM commentary is governed purely by empirical measurement rather than subjective preference.

## Decision

**`render_template` is selected as the default implementation for `GET /reports/commentary`. The LLM narrator is NOT enabled in production.**

On 2026-08-06, `scripts/eval_reporting.py` evaluated both approaches on N = 24 report payloads (seed=42, model `groq/llama-3.3-70b-versatile` under `LLM_MODE=live`).

### Measured Evidence (`docs/notes/2026-08-06-m8a-reporting-raw.json`)

**These numbers were re-measured on 2026-08-06 after review found the first run's scoring defective; the first run's figures are kept below so the correction is visible rather than silent.**

| Metric | LLM (`llama-3.3-70b-versatile`) | Template (`render_template`) | Target / Requirement |
|---|---|---|---|
| **Numeric Fidelity** (pre-guard) | **0.8750** (21/24 answered) | **1.0000** (24/24) | `fidelity_llm >= 0.90` |
| **Coverage** (over-budget depts named) | **0.5714** (12/21) | **1.0000** (21/21) | `coverage_llm > coverage_template` |
| Transport failures (not scored as fidelity misses) | 0 | — | — |

1. **Numeric Fidelity**: 3 of 24 narratives quoted a number no fact contained, all three the same one — `100`, from the phrase **"dưới 100%"** ("below 100%"). That is a rhetorical percentage rather than a figure read off the data, but the rule does not have a category for that: `100` is not in `ReportFacts`, so the guard rejects it. This is the guard's real cost, stated plainly, and it is not the "attempted rounding" the first cut of this ADR asserted from an artefact that could not support the claim.
2. **Coverage**: On the 21 payloads that had an over-budget department to name, the LLM named all of them in 12 (0.5714); the rest opened with generic prose — *"Báo cáo chi phí cuối kỳ cho thấy một số vấn đề"* — without naming a department. `render_template` names every one by construction.

Because neither condition of the shipping rule was satisfied (`0.5714 <= 1.0000` and `0.8750 < 0.90`), the pre-announced rule dictates that `render_template` is selected.

### What the first run got wrong, and why the verdict still stands

The 2026-08-06 review found three scoring defects, all in the same direction — **they flattered the LLM**:

- `narrate()` returns the *template's* prose when the guard rejects, and the script scored `narration.commentary` as the model's. Three rejected rows were counted as LLM **coverage hits** that the template had earned.
- Coverage counted payloads with no over-budget department as hits for both sides (`all([])` is `True`), inflating both toward 1.0. Coverage is now computed only over the 21 payloads where the question applies.
- A transport failure (rate limit, replay miss) scored as a *fidelity* failure of the model. It did not fire in either run — 0 unanswered — but it is now measured and reported separately.

First run, as published: fidelity 0.8333, coverage 0.5000 (12/24). Corrected: fidelity 0.8750, coverage 0.5714 (12/21). **The decision is unchanged under both** — the LLM fails the rule either way — but the published figures now describe the model rather than a mixture of the model and its own fallback.

## Consequences

- **`GET /reports/commentary` serves `render_template` prose** with `source="template"`.
- **`narrate()`, `ReportCommentary`, and the numeric-fidelity guard remain in the codebase and fully tested** (`tests/test_reporting.py`). The guard remains a published mechanism proving arithmetic safety over free text.
- **Zero API cost and zero latency overhead** on report commentary calls in production.
- **Reproducible artefact**: The raw measurement dataset is recorded in `docs/notes/2026-08-06-m8a-reporting-raw.json`.
