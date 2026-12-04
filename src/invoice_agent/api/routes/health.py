"""Liveness that actually checks the thing it claims to check, plus UI metadata."""

import pathlib
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import text

from invoice_agent.config import get_settings
from invoice_agent.db.engine import get_engine
from invoice_agent.db.repositories import reference

router = APIRouter(tags=["health"])

SAMPLE_INVOICE_FILES: tuple[str, ...] = (
    "INV-0001.xml",
    "INV-0002.xml",
    "INV-0003.xml",
    "INV-0041.xml",
    "INV-0101.xml",
    "INV-0151.xml",
)
_FALLBACK_DEPARTMENTS: list[str] = ["ADMIN", "IT", "MKT", "OPS", "SALES"]
_CORPUS_DIR = pathlib.Path("corpus")


@router.get("/health")
def health() -> Any:
    """PINGS POSTGRES. A health check that does not touch the database reports
    healthy while the database is gone — worse than no health check, because a
    deploy pipeline believes it.

    `get_engine` is module-level so a test can replace it; that is also how the
    unreachable branch is exercised without stopping the container.
    """
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse(
            status_code=503, content={"status": "degraded", "database": "unreachable"}
        )
    return {"status": "ok", "database": "ok"}


@router.get("/meta")
def meta() -> dict[str, Any]:
    """Read-only environment metadata for the web UI."""
    departments: list[str] = list(_FALLBACK_DEPARTMENTS)
    try:
        with get_engine().connect() as conn:
            rows = reference.list_departments(conn)
            codes = sorted({str(r["code"]) for r in rows if r.get("code")})
            if codes:
                departments = codes
    except Exception:
        pass
    sample_files = [
        name for name in SAMPLE_INVOICE_FILES if (_CORPUS_DIR / name).is_file()
    ]
    return {
        "llm_mode": get_settings().llm_mode,
        "departments": departments,
        "sample_files": sample_files,
    }


@router.get("/samples/{filename}")
def download_sample(filename: str) -> FileResponse:
    """Serve allowlisted synthetic corpus XML samples for one-click web UI demos."""
    if filename not in SAMPLE_INVOICE_FILES:
        raise HTTPException(status_code=404, detail="sample not found")
    path = _CORPUS_DIR / filename
    if not path.is_file():
        raise HTTPException(status_code=404, detail="sample file unavailable")
    return FileResponse(path, media_type="application/xml", filename=filename)
