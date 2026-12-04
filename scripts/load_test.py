"""100-invoice replay load test with Step 0 coverage verification (M8-C spec §2).

Checks replay fixture coverage BEFORE measuring throughput and refuses to
report a target N that the replay cache cannot actually sustain.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import pathlib
import platform
import threading
import time
import uuid
from typing import Any

from scripts.generator import manifest as manifest_mod
from scripts.seed_reference import seed as seed_reference_data
from sqlalchemy import text

from invoice_agent.agents import audit, classification
from invoice_agent.config import get_settings
from invoice_agent.db.engine import get_owner_engine
from invoice_agent.extraction.xml_parser import parse_invoice_xml
from invoice_agent.graphs import batch as batch_mod
from invoice_agent.llm.gateway import LLMGateway

DEFAULT_CORPUS = pathlib.Path("corpus")
DEFAULT_OUT = pathlib.Path("docs/notes/2026-08-06-m8c-load-test-raw.json")

_TRUNCATE_SQL = """
TRUNCATE TABLE
    app.journal_entry_lines,
    app.journal_entries,
    app.approvals,
    app.budget_consumption,
    app.invoice_flags,
    app.invoice_line_items,
    app.episodic_decisions,
    app.llm_calls,
    app.invoices,
    app.batches,
    app.vendors
RESTART IDENTITY CASCADE
"""


def percentile(values: list[float], p: float) -> float:
    """Nearest-rank percentile in [0, 100]."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, math.ceil((p / 100.0) * len(ordered)))
    return ordered[min(rank - 1, len(ordered) - 1)]


def check_replay_coverage(
    corpus_dir: pathlib.Path,
    *,
    target_n: int,
    gateway: LLMGateway | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Verify which XML corpus entries have full replay coverage for classify + audit."""
    gw = gateway or LLMGateway(get_settings())
    rows = manifest_mod.read_manifest(corpus_dir / "manifest.jsonl")
    xml_rows = [row for row in rows if row.get("source_type") == "xml"]

    covered: list[dict[str, Any]] = []
    missed: list[str] = []
    for row in xml_rows:
        inv_id = str(row["invoice_id"])
        xml_path = corpus_dir / pathlib.Path(str(row["path"])).name
        try:
            data = parse_invoice_xml(xml_path.read_bytes())
            cls_result = classification.classify(data, gateway=gw)
            audit.audit(data, cls_result, gateway=gw)
            covered.append(row)
        except Exception:  # noqa: BLE001 - any parse/replay failure disqualifies coverage
            missed.append(inv_id)
        if len(covered) >= target_n and not missed:
            continue
    return covered, missed


def select_batch_size(covered_count: int, target_n: int) -> int:
    """Never report target_n if fewer covered invoices exist."""
    if covered_count <= 0:
        raise SystemExit("Zero replay-covered invoices found; refusing to run load test.")
    return min(target_n, covered_count)


def _reset_and_seed_db() -> None:
    engine = get_owner_engine()
    with engine.begin() as conn:
        conn.execute(text(_TRUNCATE_SQL))
        seed_reference_data(conn)


def run_load_test(
    *,
    count: int = 100,
    corpus_dir: pathlib.Path = DEFAULT_CORPUS,
    out_path: pathlib.Path = DEFAULT_OUT,
    truncate: bool = False,
) -> dict[str, Any]:
    """Run coverage check then measure a replay-backed batch of up to `count` invoices."""
    settings = get_settings()
    if settings.llm_mode != "replay":
        raise SystemExit(
            f"load_test requires LLM_MODE=replay (got {settings.llm_mode!r}); "
            "refusing to hit live providers."
        )

    covered_rows, missed_ids = check_replay_coverage(corpus_dir, target_n=count)
    actual_n = select_batch_size(len(covered_rows), count)
    selected = covered_rows[:actual_n]

    if truncate:
        _reset_and_seed_db()

    batch_id = str(uuid.uuid4())
    inputs: list[dict[str, Any]] = []
    for row in selected:
        xml_path = corpus_dir / pathlib.Path(str(row["path"])).name
        inputs.append(
            {
                "batch_id": batch_id,
                "invoice_id": str(row["invoice_id"]),
                "source_path": str(xml_path),
                "source_type": "xml",
                "pdf_path": None,
                "department": row.get("department"),
            }
        )

    state: dict[str, Any] = {
        "batch_id": batch_id,
        "inputs": inputs,
        "enriched": [],
        "failed": [],
        "persisted": [],
        "consumption": [],
        "raised": [],
        "unroutable": [],
        "auto": [],
        "needs_approval": [],
        "posted": [],
        "opened": [],
        "unopened": [],
        "status": "",
    }

    latencies_ms: list[float] = []
    lock = threading.Lock()
    original_enrich_one = batch_mod.enrich_one

    def _timed_enrich_one(task: dict[str, Any], *, graph: Any) -> dict[str, Any]:
        t0 = time.perf_counter()
        try:
            return original_enrich_one(task, graph=graph)
        finally:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            with lock:
                latencies_ms.append(elapsed_ms)

    batch_mod.enrich_one = _timed_enrich_one
    wall_t0 = time.perf_counter()
    try:
        final = batch_mod.build_batch_graph(max_concurrency=settings.max_concurrency).invoke(
            state,
            config={"max_concurrency": settings.max_concurrency},
        )
    finally:
        batch_mod.enrich_one = original_enrich_one
    wall_seconds = time.perf_counter() - wall_t0

    enriched = len(final.get("enriched") or [])
    failed = len(final.get("failed") or [])
    persisted = len(final.get("persisted") or [])
    auto = len(final.get("auto") or [])
    needs_approval = len(final.get("needs_approval") or [])
    posted = len(final.get("posted") or [])
    opened = len(final.get("opened") or [])
    unopened = len(final.get("unopened") or [])
    raised_flags = len(final.get("raised") or [])

    report: dict[str, Any] = {
        "target_n": count,
        "coverage_checked_total": len(covered_rows) + len(missed_ids),
        "coverage_covered": len(covered_rows),
        "coverage_missed_ids": missed_ids,
        "actual_n": actual_n,
        "max_concurrency": settings.max_concurrency,
        "llm_mode": settings.llm_mode,
        "machine": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "processor": platform.processor(),
            "cpu_count": os.cpu_count(),
            "python_version": platform.python_version(),
        },
        "wall_clock_seconds": round(wall_seconds, 3),
        "throughput_invoices_per_sec": round(actual_n / wall_seconds, 2) if wall_seconds > 0 else 0.0,
        "per_invoice_ms": {
            "min": round(min(latencies_ms), 2) if latencies_ms else 0.0,
            "p50": round(percentile(latencies_ms, 50), 2),
            "p95": round(percentile(latencies_ms, 95), 2),
            "max": round(max(latencies_ms), 2) if latencies_ms else 0.0,
            "mean": round(sum(latencies_ms) / len(latencies_ms), 2) if latencies_ms else 0.0,
        },
        "counts": {
            "enriched": enriched,
            "failed": failed,
            "persisted": persisted,
            "auto": auto,
            "needs_approval": needs_approval,
            "posted": posted,
            "opened": opened,
            "unopened": unopened,
            "raised_flags": raised_flags,
        },
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 100-invoice replay load test.")
    parser.add_argument("--count", type=int, default=100)
    parser.add_argument("--corpus", type=pathlib.Path, default=DEFAULT_CORPUS)
    parser.add_argument("--out", type=pathlib.Path, default=DEFAULT_OUT)
    parser.add_argument("--truncate", action="store_true")
    args = parser.parse_args()
    report = run_load_test(
        count=args.count,
        corpus_dir=args.corpus,
        out_path=args.out,
        truncate=args.truncate,
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
