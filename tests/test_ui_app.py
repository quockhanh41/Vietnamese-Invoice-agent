"""Smoke tests for the Streamlit script.

The ONLY test that can catch an AttributeError in `app.py` — no client test
reaches it, and the app is the milestone's actual artefact. Fragile by nature:
AppTest re-executes the script in a harness that is not a browser. If it becomes
unmaintainable, DELETE it and say so in the note; never leave it skipped, because
a skipped test reports as a pass.
"""

import pytest

pytest.importorskip("streamlit", minversion="1.28")

from streamlit.testing.v1 import AppTest  # noqa: E402

APP = "src/invoice_agent/ui/app.py"
PAGES = ["Tải lên hóa đơn", "Hàng chờ duyệt", "Chi tiết & quyết định", "Báo cáo"]


def test_the_app_renders_when_the_api_is_unreachable():
    """No server is listening in this process. The app must say so in Vietnamese
    rather than raising — which is both the correct reviewer experience and what
    makes every other AppTest case possible."""
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception, f"app raised: {at.exception}"
    assert any("Không kết nối được" in str(e.value) for e in at.error), (
        "an unreachable API must produce a Vietnamese error, not a blank page"
    )


@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders_with_stubbed_data(page, monkeypatch):
    """Layout smoke. Stubs the client so the pages render real widgets without a
    server; catches the AttributeError class of bug that turns the demo into a
    stack trace."""
    from invoice_agent.ui import client as ui

    monkeypatch.setattr(ui, "health", lambda **kw: {"status": "ok", "database": "ok"})
    monkeypatch.setattr(ui, "departments", lambda **kw: ["ADMIN", "MKT"])
    monkeypatch.setattr(
        ui,
        "pending_approvals",
        lambda **kw: [
            {
                "invoice_id": "11111111-1111-1111-1111-111111111111",
                "approval_id": "2",
                "thread_id": "appr:1",
                "requested_at": "2026-08-01T00:00:00+00:00",
            }
        ],
    )
    monkeypatch.setattr(
        ui,
        "approval_detail",
        lambda _id, **kw: {
            "invoice_id": _id,
            "approval_id": "2",
            "decision": None,
            "interrupt_payload": {
                "invoice": {"invoice_number": "1"},
                "flags": [],
                "suggestions": [],
            },
            "suggestions": {},
        },
    )
    monkeypatch.setattr(
        ui,
        "get_invoice",
        lambda _id, **kw: {"invoice": {"id": _id}, "lines": [], "flags": []},
    )
    monkeypatch.setattr(ui, "budget_report", lambda **kw: [{"department_code": "ADMIN"}])
    monkeypatch.setattr(ui, "flag_report", lambda **kw: [])
    monkeypatch.setattr(ui, "posting_report", lambda **kw: [])
    monkeypatch.setattr(ui, "cost_report", lambda **kw: {"calls": 0})

    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["page"] = page
    at.run()
    assert not at.exception, f"page {page!r} raised: {at.exception}"


def test_sidebar_shows_guided_steps_and_pending_badge(monkeypatch):
    from invoice_agent.ui import client as ui

    monkeypatch.setattr(ui, "departments", lambda **kw: ["MKT"])
    monkeypatch.setattr(
        ui,
        "pending_approvals",
        lambda **kw: [
            {
                "invoice_id": "11111111-1111-1111-1111-111111111111",
                "approval_id": "2",
                "thread_id": "appr:1",
                "requested_at": "2026-08-01T00:00:00+00:00",
            }
        ],
    )

    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    labels = [at.sidebar.radio[0].format_func(p) for p in PAGES]
    assert "2. Hàng chờ duyệt (1)" in labels
    assert any("Hướng dẫn nhanh" in str(exp.label) for exp in at.sidebar.expander)


def test_queue_page_has_one_click_review_button(monkeypatch):
    from invoice_agent.ui import client as ui

    monkeypatch.setattr(
        ui,
        "pending_approvals",
        lambda **kw: [
            {
                "invoice_id": "11111111-1111-1111-1111-111111111111",
                "approval_id": "2",
                "thread_id": "appr:1",
                "requested_at": "2026-08-01T00:00:00+00:00",
                "file_name": "hoa-don-86194.pdf",
                "invoice_number": "86194",
                "seller_name": "CONG TY TEST",
                "total_amount": "90000",
                "department": "MKT",
                "first_item": "Goi luyen noi",
                "flag_codes": ["NEW_VENDOR", "BUDGET_UNRECONCILED"],
            }
        ],
    )

    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["page"] = PAGES[1]
    at.run()
    assert not at.exception
    assert any("Mở chi tiết & duyệt" in b.label for b in at.button)
    formatted = at.selectbox[0].format_func("11111111-1111-1111-1111-111111111111")
    assert "hoa-don-86194.pdf" in formatted
    assert "CONG TY TEST" in formatted
    assert "90.000 đ" in formatted
    assert "MKT (AI gợi ý)" in formatted


def test_detail_page_renders_human_summary_and_vietnamese_flag_meaning(monkeypatch):
    from invoice_agent.ui import client as ui

    inv_id = "11111111-1111-1111-1111-111111111111"
    monkeypatch.setattr(
        ui,
        "pending_approvals",
        lambda **kw: [
            {
                "invoice_id": inv_id,
                "approval_id": "2",
                "thread_id": f"appr:{inv_id}",
                "requested_at": "2026-08-01T00:00:00+00:00",
                "file_name": "INV-0001.xml",
                "invoice_number": "00000901",
                "seller_name": "CONG TY TEST",
                "total_amount": "20000000",
            }
        ],
    )
    monkeypatch.setattr(
        ui,
        "approval_detail",
        lambda _id, **kw: {
            "invoice_id": _id,
            "approval_id": "2",
            "decision": None,
            "interrupt_payload": {
                "invoice": {
                    "invoice_number": "00000901",
                    "invoice_series": "C26TAA",
                    "issue_date": "2026-07-20",
                    "seller_name": "CONG TY TEST",
                    "seller_tax_code": "0100000001",
                    "total_amount": "20000000",
                    "source_path": "uploads/batch-1/INV-0001.xml",
                    "lines": [
                        {
                            "description": "Chi phi quang cao",
                            "unit": "Goi",
                            "quantity": "1",
                            "unit_price": "20000000",
                            "amount": "20000000",
                        }
                    ],
                },
                "flags": [{"code": "BUDGET_BREACH", "severity": "critical"}],
                "suggestions": [],
            },
        },
    )

    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["selected_invoice_id"] = inv_id
    at.session_state["page"] = PAGES[2]
    at.run()
    assert not at.exception
    assert any(m.value == "00000901" for m in at.metric)
    assert "INV-0001.xml" in at.selectbox[0].format_func(inv_id)
    line_records = at.dataframe[0].value.to_dict(orient="records")
    assert any(r.get("Mô tả hàng hóa / dịch vụ") == "Chi phi quang cao" for r in line_records)
    flag_records = at.dataframe[1].value.to_dict(orient="records")
    assert any("Vượt hạn mức ngân sách" in str(r.get("diễn_giải", "")) for r in flag_records)

