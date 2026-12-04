"""The Streamlit approval UI — layout only.

NO HTTP HERE. Every call goes through `ui/client.py`, because Streamlit reruns
this script top to bottom on every interaction and nothing in it is reachable by
a unit test. `tests/test_ui_boundary.py` asserts this file contains no HTTP client logic.

On-screen copy is Vietnamese: a Vietnamese accountant reads it, which CLAUDE.md
puts on the product side of the authoring-language rule.
"""

import pathlib
import time
from typing import Any

import streamlit as st

from invoice_agent.config import get_settings
from invoice_agent.ui import client as api

_SAMPLE_INVOICE_FILES = (
    "INV-0001.xml",
    "INV-0002.xml",
    "INV-0003.xml",
    "INV-0041.xml",
    "INV-0101.xml",
    "INV-0151.xml",
)
_CORPUS_DIR = pathlib.Path("corpus")

PAGES = ["Tải lên hóa đơn", "Hàng chờ duyệt", "Chi tiết & quyết định", "Báo cáo"]


def _guard(call: Any, *args: Any, **kwargs: Any) -> Any:
    """Run a client call, or render a Vietnamese error and return None.

    Catches `HTTPError` as well as `ApiError` because the API being DOWN is
    the most likely failure a reviewer meets, and it is also the state
    `AppTest` runs in — so this is what makes the smoke test able to assert
    something other than "it crashed".
    """
    from httpx import HTTPError

    try:
        return call(*args, **kwargs)
    except api.ApiError as exc:
        st.error(f"API trả về lỗi {exc.status_code}: {exc.detail}")
    except HTTPError:
        st.error("Không kết nối được tới API. Hãy chạy `make demo` hoặc `make api`.")
    return None


def page_upload() -> None:
    st.header("Tải lên hóa đơn")
    st.warning(
        "Chỉ sử dụng hóa đơn tổng hợp (synthetic); không tải lên hóa đơn có dữ liệu cá nhân thật."
    )
    if get_settings().llm_mode == "replay":
        st.info(
            "Chế độ demo (`LLM_MODE=replay`): hóa đơn mới tải lên vẫn được đọc XML và kiểm tra "
            "số học/quy tắc deterministic, nhưng không thể phân loại bằng LLM nếu thiếu API key. "
            "Hãy chọn các mẫu đã ghi replay bên dưới để chạy trọn vẹn pipeline."
        )

    depts = _guard(api.departments) or []
    department = st.selectbox("Phòng ban (để trống thì không đối chiếu ngân sách)", ["—", *depts])
    available_samples = [
        name for name in _SAMPLE_INVOICE_FILES if (_CORPUS_DIR / name).is_file()
    ]
    selected_samples = (
        st.multiselect(
            "Chọn hóa đơn mẫu có sẵn fixture replay",
            available_samples,
        )
        if available_samples
        else []
    )
    uploaded = st.file_uploader("Hoặc chọn file XML/PDF tổng hợp", accept_multiple_files=True)

    if st.button("Xử lý") and (uploaded or selected_samples):
        payload: list[tuple[str, bytes]] = [
            (name, (_CORPUS_DIR / name).read_bytes()) for name in selected_samples
        ]
        if uploaded:
            payload.extend((f.name, f.getvalue()) for f in uploaded)
        started = _guard(
            api.upload_batch, payload, department=None if department == "—" else department
        )
        if started is None:
            return
        with st.status("Đang xử lý…", expanded=True) as box:
            summary: dict[str, Any] = {}
            for _ in range(120):  # 60s at 0.5s — a live batch measured 20.4s at M5-B
                summary = _guard(api.get_batch, started["batch_id"]) or {}
                if not summary:
                    return
                st.write(
                    f"đã lưu {summary['persisted']} · đã hạch toán {summary['posted']}"
                    f" · chờ duyệt {summary['pending_approval']}"
                )
                if summary.get("status") in ("completed", "failed"):
                    break
                time.sleep(0.5)
            box.update(label=f"Xong — trạng thái {summary.get('status')}", state="complete")


def page_queue() -> None:
    st.header("Hàng chờ duyệt")
    rows = _guard(api.pending_approvals)
    if rows is None:
        return
    if not rows:
        st.info("Không có hóa đơn nào đang chờ duyệt.")
        return
    st.dataframe(rows, use_container_width=True)
    st.caption("Sao chép `invoice_id` sang tab “Chi tiết & quyết định”.")


def page_detail() -> None:
    st.header("Chi tiết & quyết định")
    invoice_id = st.text_input("invoice_id")
    if not invoice_id:
        st.info("Nhập `invoice_id` từ hàng chờ duyệt.")
        return

    detail = _guard(api.approval_detail, invoice_id)
    if detail is None:
        return
    if detail.get("decision") is not None:
        st.warning(f"Hóa đơn này đã được quyết định: {detail['decision']}.")

    payload = detail.get("interrupt_payload") or {}
    st.subheader("Hóa đơn")
    st.json(payload.get("invoice", {}))
    st.subheader("Cảnh báo")
    st.dataframe(payload.get("flags") or [], use_container_width=True)
    st.subheader("Gợi ý từ lần duyệt trước")
    st.dataframe(payload.get("suggestions") or [], use_container_width=True)

    with st.form("quyet_dinh"):
        decision = st.radio(
            "Quyết định",
            ["approved", "rejected", "edited"],
            format_func=lambda v: {
                "approved": "Duyệt",
                "rejected": "Từ chối",
                "edited": "Duyệt có sửa",
            }[v],
        )
        # Free text because there is no auth — design §11.3 cut it, and the API
        # records what the client claims. Said on screen rather than defaulted.
        decided_by = st.text_input("Người duyệt (chưa có đăng nhập — tự khai)")
        reason = st.text_area("Lý do")
        if st.form_submit_button("Gửi quyết định"):
            if not decided_by:
                st.error("Phải nhập tên người duyệt.")
                return
            result = _guard(
                api.submit_decision,
                invoice_id,
                decision=decision,
                decided_by=decided_by,
                reason=reason or None,
            )
            if result is not None:
                st.success(
                    f"Đã ghi nhận: {result['decision']} · bút toán {result.get('entry_id')}"
                )


def page_reports() -> None:
    st.header("Báo cáo")

    period = st.text_input("Kỳ (YYYY-MM)", value="2026-07")
    note = _guard(api.commentary, period)
    if note:
        st.info(note["summary"])
        for line in note["observations"]:
            st.write(f"- {line}")
        # Which one wrote it is not decoration: the model's version is used only
        # when every number in it is one Python computed (agents/reporting.py).
        st.caption(f"Nguồn nhận xét: {note['source']}")

    # Scoped to the SAME period as the commentary above. Fetching every period
    # here while the narrative spoke about one was a real disagreement waiting
    # for a second period to exist (review 2026-08-06) — and this module's whole
    # promise is that the narrative and the dashboard cannot disagree.
    budgets = _guard(api.budget_report, period=period) or []
    st.subheader("Ngân sách")
    if budgets:
        # float() is DISPLAY ONLY. Money is Decimal everywhere else in this
        # system (M1); a float that reached the API or the database would lose
        # the last đồng. st.bar_chart cannot plot Decimal.
        #
        # Keyed by department AND category: a department may hold several budget
        # rows, and keying on the code alone silently dropped all but the last.
        chart = {
            (
                row["department_code"]
                if not row.get("category")
                else f"{row['department_code']}/{row['category']}"
            ): {
                "Hạn mức": float(row.get("amount_limit", 0)),
                "Đã dùng": float(row.get("consumed", 0)),
            }
            for row in budgets
            if "department_code" in row
        }
        st.bar_chart(chart)
    st.dataframe(budgets, use_container_width=True)

    flags = _guard(api.flag_report) or []
    st.subheader("Cảnh báo theo mã")
    if flags:
        st.bar_chart({row["code"]: row["total"] for row in flags})
    st.dataframe(flags, use_container_width=True)

    posting = _guard(api.posting_report) or []
    st.subheader("Hạch toán tự động vs người duyệt")
    if posting:
        st.bar_chart({row["posting_authority"]: row["entries"] for row in posting})
    st.dataframe(posting, use_container_width=True)

    st.subheader("Chi phí LLM")
    st.json(_guard(api.cost_report) or {})



def main() -> None:
    st.set_page_config(page_title="Trợ lý hóa đơn", layout="wide")
    st.sidebar.title("Trợ lý hóa đơn")
    page = st.sidebar.radio("Trang", PAGES, key="page")
    {
        PAGES[0]: page_upload,
        PAGES[1]: page_queue,
        PAGES[2]: page_detail,
        PAGES[3]: page_reports,
    }[page]()


main()
