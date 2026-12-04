"""The reviewer queue and the decision endpoint.

THIS ROUTE ADDS NO LOGIC. `POST /approvals/{invoice_id}/decision` calls
`approval.submit_decision` and returns what it returns. That is what makes
"interrupt is transport-agnostic" (M7's artefact) a demonstration rather than a
claim — a test, a script, this route and later MCP all drive the same function.

It must never import the guard module or the journal repository directly:
`tests/test_api_boundary.py` enforces it. A route that did could choose its own
`posting_authority`, and the HTTP layer would become a second door to the ledger.
"""

import pathlib
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException

from invoice_agent.api.schemas import DecisionRequest
from invoice_agent.db.engine import get_engine
from invoice_agent.db.repositories import approvals as approvals_repo
from invoice_agent.db.repositories import vendors as vendors_repo
from invoice_agent.graphs import approval

router = APIRouter(prefix="/approvals", tags=["approvals"])


def _lookup_vendor_name(
    conn: Any, tax_code: Any, cache: dict[str, str | None]
) -> str | None:
    if not tax_code:
        return None
    key = str(tax_code)
    if key not in cache:
        vendor = vendors_repo.get_vendor(conn, key)
        cache[key] = str(vendor["name"]) if vendor and vendor.get("name") else None
    return cache[key]


@router.get("")
def pending() -> list[dict[str, Any]]:
    with get_engine().begin() as conn:
        rows = approvals_repo.list_pending(conn)
        vendor_cache: dict[str, str | None] = {}
        result: list[dict[str, Any]] = []
        for r in rows:
            raw_payload = r.get("interrupt_payload")
            payload = raw_payload if isinstance(raw_payload, dict) else {}
            raw_inv = payload.get("invoice")
            invoice = raw_inv if isinstance(raw_inv, dict) else {}
            raw_flags = payload.get("flags")
            flags = raw_flags if isinstance(raw_flags, list) else []
            raw_lines = invoice.get("lines")
            lines = raw_lines if isinstance(raw_lines, list) else []
            first_item = (
                lines[0].get("description")
                if lines and isinstance(lines[0], dict)
                else None
            )
            source_path = invoice.get("source_path")
            tax_code = invoice.get("seller_tax_code")
            seller_name = _lookup_vendor_name(conn, tax_code, vendor_cache) or invoice.get(
                "seller_name"
            )
            result.append(
                {
                    "invoice_id": str(r["invoice_id"]),
                    "approval_id": str(r["id"]),
                    "thread_id": r["thread_id"],
                    "requested_at": r["requested_at"].isoformat(),
                    "file_name": pathlib.Path(str(source_path)).name if source_path else None,
                    "invoice_number": invoice.get("invoice_number"),
                    "invoice_series": invoice.get("invoice_series"),
                    "seller_tax_code": tax_code,
                    "seller_name": seller_name,
                    "issue_date": invoice.get("issue_date"),
                    "total_amount": invoice.get("total_amount"),
                    "department": invoice.get("department"),
                    "category": invoice.get("category"),
                    "first_item": first_item,
                    "flag_codes": [
                        str(f["code"])
                        for f in flags
                        if isinstance(f, dict) and f.get("code")
                    ],
                }
            )
    return result


@router.get("/{invoice_id}")
def detail(invoice_id: uuid.UUID) -> dict[str, Any]:
    with get_engine().begin() as conn:
        row = approvals_repo.get_by_invoice(conn, invoice_id)
        if row is None:
            raise HTTPException(status_code=404, detail=f"no approval for invoice {invoice_id}")
        payload = row["interrupt_payload"]
        if isinstance(payload, dict) and isinstance(payload.get("invoice"), dict):
            invoice = dict(payload["invoice"])
            if not invoice.get("seller_name") and invoice.get("seller_tax_code"):
                vendor = vendors_repo.get_vendor(conn, str(invoice["seller_tax_code"]))
                if vendor and vendor.get("name"):
                    invoice["seller_name"] = vendor["name"]
            payload = {**payload, "invoice": invoice}
    return {
        "invoice_id": str(row["invoice_id"]),
        "approval_id": str(row["id"]),
        "decision": row["decision"],
        # Vietnamese flag narratives pass through untranslated.
        "interrupt_payload": payload,
        "suggestions": row["suggestions"],
    }


@router.post("/{invoice_id}/decision")
def decide(invoice_id: uuid.UUID, body: DecisionRequest) -> dict[str, Any]:
    with get_engine().begin() as conn:
        row = approvals_repo.get_by_invoice(conn, invoice_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"no approval for invoice {invoice_id}")
    if row["decision"] is not None:
        raise HTTPException(
            status_code=409,
            detail=f"invoice {invoice_id} was already {row['decision']}",
        )

    result = approval.submit_decision(
        invoice_id=str(invoice_id),
        decision=body.decision,
        decided_by=body.decided_by,
        reason=body.reason,
        corrections=body.corrections,
    )
    return {
        "invoice_id": str(invoice_id),
        "decision": body.decision,
        "status": result.get("status"),
        "entry_id": result.get("entry_id"),
    }
