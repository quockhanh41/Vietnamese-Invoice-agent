"""Idempotent demo loader for container startup (M8-C spec §1.3).

Seeds the MKT July-2026 overspend batch ONLY when `app.invoices` is empty so
container restarts never duplicate data or overwrite reviewer decisions.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from scripts.load_gate_overspend import load
from sqlalchemy import text
from sqlalchemy.engine import Connection

from invoice_agent.config import get_settings
from invoice_agent.db.engine import get_engine


def seed_if_empty(
    *,
    conn: Connection | None = None,
    loader: Callable[[], dict[str, Any]] | None = None,
) -> bool:
    """Load the replay-backed demo batch iff `app.invoices` has zero rows.

    Returns True when seeding ran, False when existing data was preserved.
    """
    if conn is None:
        with get_engine().connect() as owned:
            return seed_if_empty(conn=owned, loader=loader)

    existing = int(conn.execute(text("SELECT COUNT(*) FROM app.invoices")).scalar_one())
    if existing > 0:
        print(f"seed_demo: app.invoices already has {existing} rows; skipping.")
        return False

    if get_settings().llm_mode != "replay":
        raise SystemExit(
            "seed_demo requires LLM_MODE=replay so startup never touches external LLM APIs."
        )

    run_loader = loader or load
    summary = run_loader()
    print(
        "seed_demo: seeded "
        f"persisted={len(summary.get('persisted') or [])} "
        f"posted={len(summary.get('posted') or [])} "
        f"opened={len(summary.get('opened') or [])}"
    )
    return True


def main() -> None:
    seed_if_empty()


if __name__ == "__main__":
    main()
