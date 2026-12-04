"""The Streamlit approval UI — layout only.

NO HTTP HERE. Every call goes through `ui/client.py`, because Streamlit reruns
this script top to bottom on every interaction and nothing in it is reachable by
a unit test. `tests/test_ui_boundary.py` asserts this file contains no HTTP client logic.

On-screen copy is Vietnamese: a Vietnamese accountant / HR user reads it, which
CLAUDE.md puts on the product side of the authoring-language rule.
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

_FLAG_EXPLANATIONS_VI: dict[str, str] = {
    "BUDGET_BREACH": "Vượt hạn mức ngân sách tháng của phòng ban — bắt buộc người duyệt quyết định.",
    "BUDGET_WARNING": "Chi tiêu sắp chạm ngưỡng cảnh báo ngân sách của phòng ban.",
    "BUDGET_UNRECONCILED": "Chưa xác định phòng ban nên chưa đối chiếu được ngân sách.",
    "ARITHMETIC_MISMATCH": "Tổng tiền hóa đơn không khớp tổng thành tiền và thuế.",
    "LINE_AMOUNT_MISMATCH": "Thành tiền dòng hàng không khớp số lượng × đơn giá.",
    "LINE_VAT_MISMATCH": "Tiền thuế VAT dòng hàng không khớp thuế suất.",
    "WORDS_DIGITS_MISMATCH": "Số tiền bằng chữ không khớp số tiền bằng số.",
    "TAX_CODE_CHECKSUM_INVALID": "Mã số thuế người bán sai cấu trúc/checksum.",
    "TAX_CODE_MISSING": "Thiếu mã số thuế người bán.",
    "DUPLICATE_INVOICE": "Hóa đơn bị trùng khóa tự nhiên (MST, mẫu, ký hiệu, số hóa đơn).",
    "NEAR_DUPLICATE": "Nghi ngờ trùng hóa đơn gần ngày với cùng nhà cung cấp và số tiền.",
    "PRICE_OUTLIER": "Giá trị hóa đơn bất thường so với lịch sử nhà cung cấp này.",
    "NEW_VENDOR": "Nhà cung cấp mới, chưa có lịch sử giao dịch trước đây.",
    "CLASSIFICATION_DISPUTED": "Hai agent phân loại và kiểm toán đưa ra kết quả khác nhau.",
}


def _inject_styles() -> None:
    """Apply lightweight CSS cards and spacing to Streamlit's built-in theme."""
    st.markdown(
        """
        <style>
        .block-container {
            padding-top: 2rem;
            padding-bottom: 2.5rem;
        }
        [data-testid="stMetric"] {
            background-color: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 12px;
            padding: 14px 16px;
            box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
        }
        [data-testid="stExpander"] {
            background-color: #FFFFFF;
            border-radius: 10px;
            border: 1px solid #E2E8F0;
        }
        [data-testid="stSidebar"] {
            border-right: 1px solid #E2E8F0;
        }
        .stButton > button, .stFormSubmitButton > button {
            border-radius: 8px;
            font-weight: 500;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _go_to(page: str) -> None:
    st.session_state["page"] = page


def _open_invoice(invoice_id: str) -> None:
    st.session_state["selected_invoice_id"] = invoice_id
    st.session_state["page"] = PAGES[2]


def _format_vnd(value: Any) -> str:
    if value is None or value == "":
        return "—"
    try:
        num = float(str(value))
    except ValueError:
        return str(value)
    if num.is_integer():
        return f"{int(num):,} đ".replace(",", ".")
    return f"{num:,.2f} đ"


def _format_department(dept: Any, flag_codes: Any) -> str:
    codes = {str(c) for c in (flag_codes or [])}
    if "BUDGET_UNRECONCILED" in codes:
        return f"{dept} (AI gợi ý)" if dept else "Chưa chọn"
    return str(dept) if dept else "—"


def _invoice_label(row: dict[str, Any]) -> str:
    """Human-recognizable label for dropdowns on Tabs 2 and 3."""
    parts: list[str] = []
    if row.get("file_name"):
        parts.append(str(row["file_name"]))
    if row.get("invoice_number"):
        parts.append(f"Số {row['invoice_number']}")
    if row.get("seller_name"):
        parts.append(str(row["seller_name"]))
    elif row.get("seller_tax_code"):
        parts.append(f"MST {row['seller_tax_code']}")
    if row.get("total_amount") not in (None, ""):
        parts.append(_format_vnd(row["total_amount"]))
    flag_codes = row.get("flag_codes") or []
    if row.get("department") or "BUDGET_UNRECONCILED" in flag_codes:
        parts.append(f"[{_format_department(row.get('department'), flag_codes)}]")
    if row.get("first_item"):
        desc = str(row["first_item"])
        parts.append(desc if len(desc) <= 45 else f"{desc[:42]}…")
    if not parts:
        req = str(row.get("requested_at") or "—")
        return f"{row.get('invoice_id', '—')} — yêu cầu lúc {req}"
    return " · ".join(parts)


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


def _render_batch_result(summary: dict[str, Any]) -> None:
    """Show clear Vietnamese outcome metrics and 1-click next-step buttons."""
    persisted = int(summary.get("persisted") or 0)
    posted = int(summary.get("posted") or 0)
    pending = int(summary.get("pending_approval") or 0)

    col1, col2, col3 = st.columns(3)
    col1.metric("Đã lưu vào hệ thống", persisted)
    col2.metric("Tự động hạch toán", posted)
    col3.metric("Cần người duyệt", pending)

    if pending > 0:
        st.warning(
            f"Có **{pending}** hóa đơn có cảnh báo hoặc vượt ngân sách đang chờ xác nhận. "
            "Bước tiếp theo: mở **Hàng chờ duyệt** để xem và phê duyệt."
        )
        st.button(
            "➡️ Mở Hàng chờ duyệt ngay",
            type="primary",
            on_click=_go_to,
            args=(PAGES[1],),
            key="cta_go_queue",
        )
    elif posted > 0:
        st.success(
            f"Tất cả **{posted}** hóa đơn đều hợp lệ và đã tự động hạch toán xong. "
            "Bạn không cần duyệt thủ công thêm."
        )
        st.button(
            "📊 Xem Báo cáo ngay",
            on_click=_go_to,
            args=(PAGES[3],),
            key="cta_go_reports",
        )
    elif persisted == 0:
        st.info(
            "Không có hóa đơn mới nào được lưu (có thể do trùng số hóa đơn đã xử lý trước đó "
            "hoặc file trích xuất thất bại và đã chuyển sang xử lý thủ công)."
        )


def page_upload(*, api_ready: bool = True) -> None:
    st.header("1. Tải lên hóa đơn")
    st.caption(
        "Sau khi bấm **Xử lý**, hệ thống tự đọc hóa đơn, kiểm tra số học/ngân sách và phân loại "
        "tài khoản: hóa đơn sạch sẽ **tự hạch toán**, hóa đơn có cảnh báo sẽ chuyển sang **Hàng chờ duyệt**."
    )
    st.warning(
        "Chỉ sử dụng hóa đơn tổng hợp (synthetic); không tải lên hóa đơn có dữ liệu cá nhân thật."
    )
    if get_settings().llm_mode == "replay":
        st.info(
            "Chế độ demo (`LLM_MODE=replay`): hóa đơn mới tải lên vẫn được đọc XML và kiểm tra "
            "số học/quy tắc deterministic, nhưng không thể phân loại bằng LLM nếu thiếu API key. "
            "Hãy chọn các mẫu đã ghi replay bên dưới để chạy trọn vẹn pipeline."
        )
    else:
        st.info(
            "Chế độ AI thực (`LLM_MODE=live`): hỗ trợ trích xuất và phân loại trực tiếp bằng AI "
            "cho cả hóa đơn mẫu lẫn mọi file XML/PDF tổng hợp bạn tải lên."
        )

    if not api_ready:
        return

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

    if st.button("Xử lý", type="primary") and (uploaded or selected_samples):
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
            status_line = st.empty()
            for _ in range(120):  # 60s at 0.5s — a live batch measured 20.4s at M5-B
                summary = _guard(api.get_batch, started["batch_id"]) or {}
                if not summary:
                    return
                status_line.write(
                    f"đã lưu {summary['persisted']} · đã hạch toán {summary['posted']}"
                    f" · chờ duyệt {summary['pending_approval']}"
                )
                if summary.get("status") in ("completed", "failed"):
                    break
                time.sleep(0.5)
            final_status = summary.get("status")
            if final_status not in ("completed", "failed"):
                box.update(
                    label="Quá 60 giây — lô vẫn đang chạy nền, hãy kiểm tra lại sau",
                    state="error",
                )
            elif final_status == "failed":
                box.update(label="Thất bại — trạng thái failed", state="error")
            else:
                box.update(label="Hoàn tất xử lý lô hóa đơn", state="complete")
                st.session_state["last_batch_summary"] = summary

    last_summary = st.session_state.get("last_batch_summary")
    if isinstance(last_summary, dict) and last_summary.get("status") == "completed":
        st.divider()
        st.subheader("Kết quả lô vừa xử lý — bước tiếp theo")
        _render_batch_result(last_summary)


def page_queue(pending_rows: list[dict[str, Any]] | None = None) -> None:
    st.header("2. Hàng chờ duyệt")
    st.caption(
        "Các hóa đơn dưới đây đang tạm dừng để chờ con người xác nhận (do có cảnh báo kiểm tra, "
        "vượt ngân sách hoặc là nhà cung cấp mới)."
    )
    rows = pending_rows if pending_rows is not None else _guard(api.pending_approvals)
    if rows is None:
        return
    if not rows:
        st.success("Hiện không có hóa đơn nào đang chờ duyệt.")
        st.button(
            "⬆️ Tải lên hóa đơn mới",
            on_click=_go_to,
            args=(PAGES[0],),
            key="queue_go_upload",
        )
        return

    table_rows = [
        {
            "Tên file": r.get("file_name") or "—",
            "Số HĐ": r.get("invoice_number") or "—",
            "Nhà cung cấp": r.get("seller_name") or r.get("seller_tax_code") or "—",
            "Nội dung chính": r.get("first_item") or "—",
            "Tổng tiền": _format_vnd(r.get("total_amount")),
            "Ngày HĐ": r.get("issue_date") or "—",
            "Phòng ban": _format_department(r.get("department"), r.get("flag_codes")),
            "Cảnh báo": ", ".join(r.get("flag_codes") or []) or "—",
            "Mã hệ thống": r.get("invoice_id") or "—",
        }
        for r in rows
    ]
    st.dataframe(table_rows, width="stretch")

    st.subheader("Chọn hóa đơn để xem chi tiết & phê duyệt")
    ids = [str(r["invoice_id"]) for r in rows if r.get("invoice_id")]
    if ids:
        row_by_id = {str(r["invoice_id"]): r for r in rows if r.get("invoice_id")}
        chosen = st.selectbox(
            "Hóa đơn đang chờ",
            ids,
            format_func=lambda inv_id: _invoice_label(row_by_id[inv_id]),
            key="queue_selected_invoice",
        )
        st.button(
            "🔍 Mở chi tiết & duyệt hóa đơn này",
            type="primary",
            on_click=_open_invoice,
            args=(chosen,),
            key="queue_open_detail_btn",
        )


def _render_invoice_summary(
    invoice: dict[str, Any], *, flag_codes: list[str] | None = None
) -> None:
    c1, c2, c3 = st.columns(3)
    c1.metric("Số hóa đơn", str(invoice.get("invoice_number") or "—"))
    c2.metric("Tổng thanh toán", _format_vnd(invoice.get("total_amount")))
    c3.metric("Ngày lập", str(invoice.get("issue_date") or "—"))

    source_path = invoice.get("source_path")
    file_name = pathlib.Path(str(source_path)).name if source_path else "—"
    c4, c5, c6 = st.columns(3)
    c4.write(f"**Tên file:** `{file_name}`")
    c5.write(f"**Nhà cung cấp:** {invoice.get('seller_name') or '—'}")
    c6.write(f"**MST người bán:** `{invoice.get('seller_tax_code') or '—'}`")

    c7, c8, c9 = st.columns(3)
    c7.write(f"**Phòng ban:** `{_format_department(invoice.get('department'), flag_codes)}`")
    c8.write(f"**Danh mục chi phí:** `{invoice.get('category') or '—'}`")
    c9.write(f"**Ký hiệu:** `{invoice.get('invoice_series') or '—'}`")

    lines = invoice.get("lines")
    if isinstance(lines, list) and lines:
        line_rows = [
            {
                "Mô tả hàng hóa / dịch vụ": line.get("description") or "—",
                "ĐVT": line.get("unit") or "—",
                "SL": line.get("quantity") if line.get("quantity") is not None else "—",
                "Đơn giá": _format_vnd(line.get("unit_price")),
                "Thành tiền": _format_vnd(line.get("amount")),
            }
            for line in lines
            if isinstance(line, dict)
        ]
        if line_rows:
            st.caption("Chi tiết dòng hàng trên hóa đơn")
            st.dataframe(line_rows, width="stretch")


def page_detail(pending_rows: list[dict[str, Any]] | None = None) -> None:
    st.header("3. Chi tiết & quyết định")
    st.caption(
        "Kiểm tra thông tin hóa đơn và lý do hệ thống gắn cờ bên dưới trước khi bấm **Duyệt** "
        "(ghi sổ kế toán) hoặc **Từ chối**."
    )

    rows = pending_rows if pending_rows is not None else (_guard(api.pending_approvals) or [])
    row_by_id = {str(r["invoice_id"]): r for r in rows if r.get("invoice_id")}
    pending_ids = list(row_by_id)
    preselected = st.session_state.get("selected_invoice_id")

    invoice_id = ""
    if pending_ids:
        default_idx = pending_ids.index(preselected) if preselected in pending_ids else 0
        invoice_id = st.selectbox(
            "Chọn hóa đơn đang chờ duyệt",
            pending_ids,
            index=default_idx,
            format_func=lambda inv_id: _invoice_label(row_by_id[inv_id]),
            key="detail_pending_select",
        )
    with st.expander("Hoặc tra cứu bằng mã `invoice_id` khác", expanded=not bool(pending_ids)):
        manual_id = st.text_input(
            "invoice_id",
            value="" if pending_ids else str(preselected or ""),
            key="detail_manual_invoice_id",
        )
        if manual_id.strip():
            invoice_id = manual_id.strip()

    if not invoice_id:
        st.info("Chưa có hóa đơn nào được chọn. Hãy chọn từ **Hàng chờ duyệt** hoặc tải lên hóa đơn mới.")
        return

    detail = _guard(api.approval_detail, invoice_id)
    if detail is None:
        return
    if detail.get("decision") is not None:
        st.warning(f"Hóa đơn này đã được quyết định: {detail['decision']}.")

    payload = detail.get("interrupt_payload") or {}
    invoice = payload.get("invoice") or {}
    flags = payload.get("flags") or []
    flag_codes = [str(f.get("code")) for f in flags if isinstance(f, dict) and f.get("code")]
    st.subheader("Tóm tắt hóa đơn")
    _render_invoice_summary(invoice, flag_codes=flag_codes)
    with st.expander("Xem dữ liệu JSON kỹ thuật"):
        st.json(invoice)

    st.subheader("Cảnh báo & lý do cần duyệt")
    if not flags:
        st.write("Không có cảnh báo chi tiết.")
    else:
        enriched_flags = [
            {
                **f,
                "diễn_giải": _FLAG_EXPLANATIONS_VI.get(
                    str(f.get("code", "")),
                    "Cảnh báo kiểm tra từ hệ thống.",
                ),
            }
            for f in flags
        ]
        st.dataframe(enriched_flags, width="stretch")

    suggestions = payload.get("suggestions") or []
    if suggestions:
        st.subheader("Gợi ý từ lần duyệt trước")
        st.dataframe(suggestions, width="stretch")

    with st.form("quyet_dinh"):
        decision = st.radio(
            "Quyết định",
            ["approved", "rejected", "edited"],
            format_func=lambda v: {
                "approved": "Duyệt (ghi bút toán kế toán)",
                "rejected": "Từ chối",
                "edited": "Duyệt có sửa",
            }[v],
        )
        # Free text because there is no auth — design §11.3 cut it, and the API
        # records what the client claims. Said on screen rather than defaulted.
        decided_by = st.text_input("Người duyệt (chưa có đăng nhập — tự khai)")
        reason = st.text_area("Lý do / ghi chú cho kế toán")
        if st.form_submit_button("Gửi quyết định", type="primary"):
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
                entry_id = result.get("entry_id")
                if entry_id:
                    st.success(
                        f"Đã ghi nhận **{result['decision']}** và hạch toán bút toán `{entry_id}`."
                    )
                else:
                    st.success(f"Đã ghi nhận quyết định **{result['decision']}**.")

    col_back, col_rep = st.columns(2)
    col_back.button(
        "⬅️ Quay lại Hàng chờ duyệt",
        on_click=_go_to,
        args=(PAGES[1],),
        key="detail_back_queue",
    )
    col_rep.button(
        "📊 Xem Báo cáo",
        on_click=_go_to,
        args=(PAGES[3],),
        key="detail_go_reports",
    )


def page_reports() -> None:
    st.header("4. Báo cáo")
    st.caption("Tổng hợp tình hình tiêu dùng ngân sách, cảnh báo và chi phí LLM theo kỳ kế toán.")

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
    st.dataframe(budgets, width="stretch")

    flags = _guard(api.flag_report) or []
    st.subheader("Cảnh báo theo mã")
    if flags:
        st.bar_chart({row["code"]: row["total"] for row in flags})
    st.dataframe(flags, width="stretch")

    posting = _guard(api.posting_report) or []
    st.subheader("Hạch toán tự động vs người duyệt")
    if posting:
        st.bar_chart({row["posting_authority"]: row["entries"] for row in posting})
    st.dataframe(posting, width="stretch")

    st.subheader("Chi phí LLM")
    st.json(_guard(api.cost_report) or {})


def main() -> None:
    st.set_page_config(page_title="Trợ lý hóa đơn", page_icon="🧾", layout="wide")
    _inject_styles()
    st.sidebar.title("Trợ lý hóa đơn")
    mode = get_settings().llm_mode
    if mode == "live":
        st.sidebar.caption("🟢 Chế độ AI thực (Live)")
    else:
        st.sidebar.caption("🔵 Chế độ Demo (Replay)")

    pending_rows = _guard(api.pending_approvals)
    pending_count = len(pending_rows) if pending_rows is not None else 0

    def _page_label(name: str) -> str:
        idx = PAGES.index(name) + 1
        if name == PAGES[1] and pending_count > 0:
            return f"{idx}. {name} ({pending_count})"
        return f"{idx}. {name}"

    page = st.sidebar.radio(
        "Quy trình làm việc",
        PAGES,
        format_func=_page_label,
        key="page",
    )

    with st.sidebar.expander("Hướng dẫn nhanh (4 bước)", expanded=True):
        st.markdown(
            "1. **Tải lên hóa đơn**: chọn phòng ban và file XML/PDF.\n"
            "2. **Hàng chờ duyệt**: chỉ hóa đơn có cảnh báo mới nằm ở đây; hóa đơn sạch tự hạch toán.\n"
            "3. **Chi tiết & quyết định**: xem lý do gắn cờ và bấm Duyệt / Từ chối.\n"
            "4. **Báo cáo**: xem ngân sách, cờ cảnh báo và chi phí."
        )

    if page == PAGES[0]:
        page_upload(api_ready=pending_rows is not None)
    elif page == PAGES[1]:
        page_queue(pending_rows=pending_rows)
    elif page == PAGES[2]:
        page_detail(pending_rows=pending_rows)
    else:
        page_reports()


main()
