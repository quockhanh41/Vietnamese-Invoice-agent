"""Mechanical traceability guard for numbers published in README.md (M8-B spec §2).

Every numeric token in README.md must either trace to `docs/eval-report.md`
(exact match or ×100 / ÷100 percentage pair under Decimal normalization) or
appear in the reviewed `ALLOWLIST` below with a one-line reason. Unparseable
numeric tokens fail CLOSED rather than being silently ignored.
"""

from __future__ import annotations

import pathlib
import re
from decimal import Decimal, InvalidOperation

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
README_PATH = REPO_ROOT / "README.md"
EVAL_REPORT_PATH = REPO_ROOT / "docs" / "eval-report.md"

_LINK_TARGET = re.compile(r"\]\([^)]*\)")
_INVOICE_ID = re.compile(r"\bINV-\d+\b")
_SECTION_REF = re.compile(r"§\d+(?:\.\d+)*")
# Match whole standalone numeric tokens; skip alphanumeric identifiers like TT133, GĐ5, M8.
_NUMBER_TOKEN = re.compile(r"(?<![A-Za-zÀ-ỹ_\d])\d[\d.,]*(?![A-Za-zÀ-ỹ_\d])")
_EN_THOUSANDS = re.compile(r"^\d{1,3}(,\d{3})+(?:\.\d+)?$")
_HUNDRED = Decimal("100")

# Non-metric numbers genuinely required by README prose/commands, each with its reason.
ALLOWLIST: dict[str, str] = {
    "1": "Numbered safety item, 1 gated MCP write tool, and ADR 0001",
    "3": "Three LangGraph graphs, three safety layers, and ADR 0003",
    "4": "ADR 0004 and roadmap §4 exclusion section reference",
    "5": "Five non-LLM enrichment nodes (5/8) and five MCP resources",
    "6": "ADR 0006 (Streamlit instead of Next.js)",
    "7": "Seven Phase-5 skills, seven MCP read tools, and ADR 0007",
    "17": "Postgres 17 container image in docker-compose.yml",
    "42": "Deterministic synthetic corpus seed (make generate)",
    "1450": "Vietnamese e-invoice XML standard QĐ-1450",
    "3.13": "Python version required by pyproject.toml",
}


def _strip_non_claims(text: str) -> str:
    """Remove markdown link targets, invoice IDs, and section citations."""
    text = _LINK_TARGET.sub("]()", text)
    text = _INVOICE_ID.sub("", text)
    return _SECTION_REF.sub("", text)


def _to_decimal(token: str) -> Decimal | None:
    """Normalize a numeric token to Decimal; return None if unparseable (fail closed)."""
    cleaned = token.rstrip(".,")
    if not cleaned:
        return None
    if _EN_THOUSANDS.match(cleaned):
        cleaned = cleaned.replace(",", "")
    try:
        return Decimal(cleaned).normalize()
    except InvalidOperation:
        return None


def extract_numbers(text: str) -> tuple[set[Decimal], list[str]]:
    """Extract normalized Decimal numbers and any unparseable numeric tokens."""
    parsed: set[Decimal] = set()
    unparseable: list[str] = []
    for match in _NUMBER_TOKEN.finditer(_strip_non_claims(text)):
        token = match.group()
        value = _to_decimal(token)
        if value is None:
            unparseable.append(token)
        else:
            parsed.add(value)
    return parsed, unparseable


def _allowlisted_values() -> set[Decimal]:
    values: set[Decimal] = set()
    for raw in ALLOWLIST:
        val = _to_decimal(raw)
        assert val is not None, f"Invalid ALLOWLIST key: {raw!r}"
        values.add(val)
    return values


def untraced_numbers(readme_text: str, report_text: str) -> list[str]:
    """Return any README numeric tokens that neither trace to report_text nor ALLOWLIST."""
    report_nums, _ = extract_numbers(report_text)
    readme_nums, unparseable = extract_numbers(readme_text)
    allowed = _allowlisted_values()

    traced_set = set(report_nums)
    for num in report_nums:
        traced_set.add((num * _HUNDRED).normalize())
        traced_set.add((num / _HUNDRED).normalize())

    offenders = [f"unparseable:{tok}" for tok in unparseable]
    for num in sorted(readme_nums):
        if num in traced_set or num in allowed:
            continue
        offenders.append(str(num))
    return offenders


def test_every_readme_number_traces_to_eval_report_or_allowlist() -> None:
    readme_text = README_PATH.read_text(encoding="utf-8")
    report_text = EVAL_REPORT_PATH.read_text(encoding="utf-8")
    offenders = untraced_numbers(readme_text, report_text)
    assert not offenders, (
        f"README.md contains numbers not traceable to docs/eval-report.md or ALLOWLIST: {offenders}"
    )


def test_readme_publishes_the_misses_and_pending_row() -> None:
    readme_text = README_PATH.read_text(encoding="utf-8")
    assert "<!-- eval-numbers:start -->" in readme_text
    assert "<!-- eval-numbers:end -->" in readme_text
    block = readme_text.split("<!-- eval-numbers:start -->", 1)[1].split(
        "<!-- eval-numbers:end -->", 1
    )[0]
    for required in ("0.000", "0.243", "22/24", "unmeasured", "pending"):
        assert required in block, f"Results block must publish miss/pending marker {required!r}"


def test_allowlist_has_no_stale_or_unreasoned_entries() -> None:
    readme_nums, _ = extract_numbers(README_PATH.read_text(encoding="utf-8"))
    for key, reason in ALLOWLIST.items():
        assert reason.strip(), f"ALLOWLIST entry {key!r} is missing a reason"
        val = _to_decimal(key)
        assert val is not None and val in readme_nums, (
            f"ALLOWLIST entry {key!r} does not appear in README.md — remove stale entry"
        )


def test_guard_catches_inflated_metric() -> None:
    report_text = EVAL_REPORT_PATH.read_text(encoding="utf-8")
    offenders = untraced_numbers("Classification accuracy 96.4%", report_text)
    assert "96.4" in offenders


def test_guard_catches_untraceable_claim() -> None:
    report_text = EVAL_REPORT_PATH.read_text(encoding="utf-8")
    offenders = untraced_numbers("Auditor precision 0.71", report_text)
    assert "0.71" in offenders


def test_guard_catches_deleted_report_row() -> None:
    readme_text = README_PATH.read_text(encoding="utf-8")
    report_lines = [
        line
        for line in EVAL_REPORT_PATH.read_text(encoding="utf-8").splitlines()
        if not line.startswith("| Classification |")
    ]
    offenders = untraced_numbers(readme_text, "\n".join(report_lines))
    assert "95.4" in offenders


def test_guard_fails_closed_on_unparseable_numeric_token() -> None:
    report_text = EVAL_REPORT_PATH.read_text(encoding="utf-8")
    offenders = untraced_numbers("Version 1.2.3.4", report_text)
    assert "unparseable:1.2.3.4" in offenders
