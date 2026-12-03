# Note — M8-A ReportingAgent & Numeric-Fidelity Guard

> **Date**: 2026-08-06 · **Milestone**: M8-A · **Status**: Completed & Verified

## Overview

M8-A built design §6.2's fifth agent — `ReportingAgent` — which provides Vietnamese period commentary over financial aggregates from `/reports`. It features an arithmetic numeric-fidelity guard (`numbers_in`) ensuring that every number in the prose was computed by Python in `ReportFacts`, rejecting unsupported numbers and falling back to `render_template`.

Following spec §4's pre-announced shipping rule, an empirical measurement was conducted comparing the LLM-generated commentary against the LLM-free template baseline on N = 24 payloads.

## Key Components Built

1. `src/invoice_agent/agents/models.py`: Added `ReportCommentary` schema (free text `summary` and `observations` only; zero decision fields).
2. `src/invoice_agent/agents/reporting.py`: Implemented `ReportFacts`, `build_facts`, `numbers_in` (Vietnamese thousand separator & decimal normalizer), `fact_numbers`, `render_template`, and `narrate`.
3. `src/invoice_agent/api/routes/reports.py`: Added `GET /reports/commentary?period=YYYY-MM` reading existing aggregates from `db/queries`.
4. `src/invoice_agent/ui/client.py` & `app.py`: Integrated `commentary()` API call and rendered three `st.bar_chart` components (budgets, flags, posting authority) plus period commentary on Streamlit.
5. `scripts/eval_reporting.py`: Evaluated numeric fidelity and department coverage for LLM vs template across N = 24 report payloads.

## Empirical Measurement & Verdict (§4)

- **Dataset**: N = 24 payloads generated with fixed seed=42 under `LLM_MODE=live` using `groq/llama-3.3-70b-versatile`.
- **Artefact**: `docs/notes/2026-08-06-m8a-reporting-raw.json`
- **Re-measured 2026-08-06** after the review below found the scoring defective. Both sets of figures are kept.

| Metric | LLM (`llama-3.3-70b-versatile`) | Template (`render_template`) | Target Rule |
|---|---|---|---|
| **Numeric Fidelity** (pre-guard) | **0.8750** (21/24 answered) | **1.0000** (24/24) | `fidelity_llm >= 0.90` |
| **Coverage** (over-budget depts named) | **0.5714** (12/21) | **1.0000** (21/21) | `coverage_llm > coverage_template` |
| Transport failures | **0** | — | not scored as fidelity misses |

First run, as originally published: fidelity **0.8333** (20/24), coverage **0.5000** (12/24).

**What the 3 fidelity misses actually were.** All three rejected the same token, `100`, from the
phrase **"dưới 100%"** — a rhetorical percentage, not a figure read off the data. `100` is in no
fact, so the guard rejects it. That is the guard's real cost, and it is *not* the "attempted
rounding" the first cut of this note and ADR 0007 both asserted from an artefact that had never
stored the prose. The artefact now stores each narrative, so the next such claim is checkable.

**What the 9 coverage misses were.** Generic openings — *"Báo cáo chi phí cuối kỳ cho thấy một số
vấn đề"* — with no department named. The template names every one by construction.

### Verdict & Shipping Decision (ADR 0007)

The LLM failed the shipping criteria under **both** the original and the corrected figures
(`0.8750 < 0.90` and `0.5714 <= 1.0000`). Per spec §4, **`render_template` is the default for
`GET /reports/commentary`**, recorded in
[ADR 0007](../adr/0007-template-not-llm-for-report-commentary.md).

## Review 2026-08-06 — what it found

The implementation reported all of this as passing. Five defects, in severity order:

1. **The numeric-fidelity guard failed OPEN.** `_to_decimal` returned `None` for tokens it could not
   parse and `numbers_in` silently dropped them, so an unparseable number counted as *supported*.
   Measured on the shipped code: a commentary claiming `99.999.999,99` — grouped thousands plus a
   decimal comma, i.e. how an accountant writes money — produced `unsupported_numbers(...) == set()`
   and was accepted. The guard's entire premise is that a number Python did not compute cannot be
   said; the ordinary Vietnamese money format walked through it. Fixed two ways: `_VN_MONEY` now
   parses that form, and anything still unparseable is treated as unsupported (**fail closed**).
2. **The eval credited the template's prose to the model.** `narrate()` returns the template's
   commentary on rejection, and the script scored `narration.commentary` as the LLM's — 3 rejected
   rows counted as LLM *coverage hits* the template had earned. `Narration.model_commentary` now
   carries what the model actually wrote, and the eval scores that.
3. **Coverage handed both sides free points.** `all([])` is `True`, so payloads with no over-budget
   department scored as hits. Coverage is now computed over the 21 payloads where the question
   applies, and the denominator is published.
4. **Two API tests and one UI test were vacuous.** Once ADR 0007 made `render_template` the default,
   the route stopped constructing `LLMGateway`, so the `unreachable_model` fixture patched a target
   nothing called and `assert source == "template"` asserted a hardcoded literal — kept importable
   only by a `# noqa: F401`. Replaced with a real guard in the shape
   `tests/test_explain_flags.py` uses: all three `LLMGateway` entry points patched to raise, plus a
   structural check that the module does not import it at all.
5. **A transport failure scored as a fidelity failure.** `l_faithful` required `source == "llm"`, so
   a rate-limited call would have read as "the model invented numbers". It never fired (0 unanswered
   in both runs), but on Groq free tier — 266 rate-limits in M5-B — it would have.

Also fixed: the M8-A closing commit had **overwritten the last line of the roadmap's PII-lesson
paragraph**, deleting the sentence that retracts the Langfuse-key warning and leaving the accusation
standing under a bare "**sai**". Restored, with a marker.

**The guard is not on the shipped path.** ADR 0007 means `narrate()` has no caller in `src/` — its
consumers are its own tests and `scripts/eval_reporting.py`. So defect 1 was never reachable in
production, and the claim that the guard "proves arithmetic safety over free text" is a claim about
a function nothing calls. Stated here rather than left implied.

## Mutation Verification

Applied individually, each turning a **named** test red, with measured output:

| # | Mutation | Test that caught it | Measured failure |
|---|---|---|---|
| 1 | Delete `if rejected:` check in `narrate()` | `test_a_fabricated_number_rejects_the_whole_commentary` | `AssertionError: assert 'llm' == 'template'` |
| 2 | Drop `_VN_THOUSANDS` handling in `_to_decimal` | `test_vietnamese_thousand_separators_collapse_to_one_number` | `AssertionError: assert set() == {Decimal('6525000')}` |
| 3 | Add `approved: bool = False` to `ReportCommentary` | `test_no_agent_model_can_authorise_anything` | `AssertionError: ... ["ReportCommentary.approved contains 'approv'"]` |
| 4 | Return `Narration(commentary, source="llm")` on rejection | `test_a_fabricated_number_rejects_the_whole_commentary` | `AssertionError: assert 'llm' == 'template'` |
| 5 | Inline a `select(...)` into `api/routes/reports.py` | `test_the_route_module_runs_no_sql_of_its_own` | `AssertionError: 'select(' in the reports route` |
| 6 | Make the guard fail open again (`value is not None and ...`) | `test_a_number_the_normalizer_cannot_read_is_unsupported_not_ignored` | `AssertionError: assert '1.234.56' in set()` |

> **Mutation 2 is recorded honestly, and it is where defect 1 hid.** The implementation plan required
> this mutation to turn `test_a_supported_number_written_vietnamese_style_survives_the_guard` red.
> Measured: that test stays **GREEN** — with thousands-grouping dropped, `6.525.000` becomes
> unparseable, gets discarded rather than flagged, and `source` stays `"llm"`, so the assertion holds
> for the wrong reason. The closing note substituted the normalizer's own unit test without recording
> the substitution, and the substitution is exactly what hid the fail-open hole. Mutation 6 is the
> guard-level test that does go red.

## Scope Exclusions

- **Trend comparison across periods**: Out of scope per spec §5 (there is one primary loaded period of real data; multi-period trends would be decorative).

## Verification

- `make check`: ruff clean, mypy clean, all tests passing.
- Keyless path (`LLM_MODE=replay` with no keys): passed cleanly.
