(() => {
  "use strict";

  const VIEW_TITLES = {
    upload: "1. Tải lên hóa đơn",
    queue: "2. Hàng chờ duyệt",
    detail: "3. Chi tiết & quyết định",
    reports: "4. Báo cáo & ngân sách",
  };

  const FLAG_EXPLANATIONS_VI = {
    BUDGET_BREACH: "Vượt hạn mức ngân sách tháng của phòng ban — bắt buộc người duyệt quyết định.",
    BUDGET_WARNING: "Chi tiêu sắp chạm ngưỡng cảnh báo ngân sách của phòng ban.",
    BUDGET_UNRECONCILED: "Chưa xác định phòng ban nên chưa đối chiếu được ngân sách.",
    ARITHMETIC_MISMATCH: "Tổng tiền hóa đơn không khớp tổng thành tiền và thuế.",
    LINE_AMOUNT_MISMATCH: "Thành tiền dòng hàng không khớp số lượng × đơn giá.",
    LINE_VAT_MISMATCH: "Tiền thuế VAT dòng hàng không khớp thuế suất.",
    WORDS_DIGITS_MISMATCH: "Số tiền bằng chữ không khớp số tiền bằng số.",
    TAX_CODE_CHECKSUM_INVALID: "Mã số thuế người bán sai cấu trúc/checksum.",
    TAX_CODE_MISSING: "Thiếu mã số thuế người bán.",
    DUPLICATE_INVOICE: "Hóa đơn bị trùng khóa tự nhiên (MST, mẫu, ký hiệu, số hóa đơn).",
    NEAR_DUPLICATE: "Nghi ngờ trùng hóa đơn gần ngày với cùng nhà cung cấp và số tiền.",
    PRICE_OUTLIER: "Giá trị hóa đơn bất thường so với lịch sử nhà cung cấp này.",
    NEW_VENDOR: "Nhà cung cấp mới, chưa có lịch sử giao dịch trước đây.",
    CLASSIFICATION_DISPUTED: "Hai agent phân loại và kiểm toán đưa ra kết quả khác nhau.",
  };

  const POSTING_LABELS_VI = {
    auto: "Tự động hạch toán (STP)",
    human_approved: "Người duyệt phê chuẩn",
    human_edited: "Người duyệt có sửa",
  };

  const state = {
    view: "upload",
    meta: { llm_mode: "live", departments: ["ADMIN", "IT", "MKT", "OPS", "SALES"], sample_files: [] },
    pendingRows: [],
    selectedFiles: [],
    selectedSamples: new Set(),
    queueSearch: "",
    queueDept: "ALL",
    selectedInvoiceId: "",
    lastBatch: null,
    reportPeriod: "2026-07",
  };

  function el(tag, attrs = {}, children = []) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "class") {
        node.className = v;
      } else if (k === "text") {
        node.textContent = String(v);
      } else if (k === "dataset" && typeof v === "object") {
        for (const [dk, dv] of Object.entries(v)) {
          if (dv !== undefined && dv !== null) node.dataset[dk] = String(dv);
        }
      } else if (k.startsWith("on") && typeof v === "function") {
        node.addEventListener(k.slice(2).toLowerCase(), v);
      } else if (v === true) {
        node.setAttribute(k, "");
      } else {
        node.setAttribute(k, String(v));
      }
    }
    const items = Array.isArray(children) ? children : [children];
    for (const child of items) {
      if (child === null || child === undefined || child === false) continue;
      if (typeof child === "string" || typeof child === "number") {
        node.appendChild(document.createTextNode(String(child)));
      } else {
        node.appendChild(child);
      }
    }
    return node;
  }

  function svgEl(tag, attrs = {}, children = []) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v !== null && v !== undefined) node.setAttribute(k, String(v));
    }
    for (const child of children) {
      if (child) node.appendChild(child);
    }
    return node;
  }

  function clearNode(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function formatVnd(value) {
    if (value === null || value === undefined || value === "") return "—";
    const num = Number(value);
    if (Number.isNaN(num)) return String(value);
    if (Number.isInteger(num)) {
      return `${num.toLocaleString("vi-VN")} đ`;
    }
    return `${num.toLocaleString("vi-VN", { maximumFractionDigits: 2 })} đ`;
  }

  function formatCompactVnd(value) {
    const num = Number(value);
    if (Number.isNaN(num)) return "0";
    if (Math.abs(num) >= 1_000_000) {
      return `${(num / 1_000_000).toFixed(1).replace(/\.0$/, "")}M`;
    }
    if (Math.abs(num) >= 1_000) {
      return `${Math.round(num / 1_000)}K`;
    }
    return String(Math.round(num));
  }

  function severityBadgeClass(severity) {
    const sev = String(severity || "").toLowerCase();
    if (sev === "critical" || sev === "high" || sev === "error") return "badge badge-critical";
    if (sev === "warn" || sev === "warning" || sev === "medium") return "badge badge-warn";
    return "badge badge-info";
  }

  function formatDepartment(dept, flagCodes) {
    const codes = Array.isArray(flagCodes) ? flagCodes : [];
    if (codes.includes("BUDGET_UNRECONCILED")) {
      return dept ? `${dept} (AI gợi ý)` : "Chưa chọn";
    }
    return dept || "—";
  }

  function invoiceLabel(row) {
    const parts = [];
    if (row.file_name) parts.push(String(row.file_name));
    if (row.invoice_number) parts.push(`Số ${row.invoice_number}`);
    if (row.seller_name) parts.push(String(row.seller_name));
    else if (row.seller_tax_code) parts.push(`MST ${row.seller_tax_code}`);
    if (row.total_amount !== null && row.total_amount !== undefined && row.total_amount !== "") {
      parts.push(formatVnd(row.total_amount));
    }
    if (row.department || (row.flag_codes || []).includes("BUDGET_UNRECONCILED")) {
      parts.push(`[${formatDepartment(row.department, row.flag_codes)}]`);
    }
    if (row.first_item) {
      const desc = String(row.first_item);
      parts.push(desc.length <= 42 ? desc : `${desc.slice(0, 39)}…`);
    }
    if (!parts.length) {
      return `${row.invoice_id || "—"} — ${row.requested_at || "—"}`;
    }
    return parts.join(" · ");
  }

  function toast(message, kind = "info") {
    const root = document.getElementById("toast-root");
    const cls = kind === "error" ? "toast is-error" : kind === "success" ? "toast is-success" : "toast";
    const item = el("div", { class: cls, text: message });
    root.appendChild(item);
    window.setTimeout(() => {
      item.remove();
    }, 4200);
  }

  async function apiJson(url, options = {}) {
    const res = await fetch(url, options);
    const contentType = res.headers.get("content-type") || "";
    let body = null;
    if (contentType.includes("application/json")) {
      body = await res.json();
    } else {
      body = await res.text();
    }
    if (!res.ok) {
      const detail =
        body && typeof body === "object" && body.detail ? body.detail : `HTTP ${res.status}`;
      throw new Error(String(detail));
    }
    return body;
  }

  function setDrawerOpen(open) {
    const sidebar = document.getElementById("sidebar");
    const backdrop = document.getElementById("sidebar-backdrop");
    const toggle = document.getElementById("menu-toggle");
    sidebar.classList.toggle("is-open", open);
    backdrop.hidden = !open;
    toggle.setAttribute("aria-expanded", String(open));
  }

  function switchView(view, { skipHash = false } = {}) {
    if (!VIEW_TITLES[view]) view = "upload";
    state.view = view;
    if (!skipHash) {
      window.location.hash = `#${view}`;
    }

    document.querySelectorAll(".view-section").forEach((sec) => {
      sec.hidden = sec.id !== `view-${view}`;
    });
    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset.view === view);
    });
    document.getElementById("topbar-title").textContent = VIEW_TITLES[view];
    setDrawerOpen(false);

    if (view === "queue") renderQueueView();
    if (view === "detail") loadDetailView();
    if (view === "reports") loadReportsView();
  }

  async function refreshStatusAndMeta() {
    const pill = document.getElementById("status-pill");
    const pillText = document.getElementById("status-pill-text");
    try {
      const [health, meta] = await Promise.all([apiJson("/health"), apiJson("/meta")]);
      state.meta = meta;
      const live = meta.llm_mode === "live";
      pill.className = health.status === "ok" ? "status-pill status-ok" : "status-pill status-error";
      pillText.textContent = live ? "AI thực (Live) · DB OK" : "Demo (Replay) · DB OK";
      renderModeBanner();
      renderUploadSelectors();
    } catch (err) {
      pill.className = "status-pill status-error";
      pillText.textContent = "Mất kết nối API / Database";
      renderModeBanner();
      toast(`Không kiểm tra được trạng thái hệ thống: ${err.message}`, "error");
    }
  }

  async function refreshPendingApprovals() {
    try {
      const rows = await apiJson("/approvals");
      state.pendingRows = Array.isArray(rows) ? rows : [];
      const badge = document.getElementById("pending-badge");
      if (state.pendingRows.length > 0) {
        badge.textContent = String(state.pendingRows.length);
        badge.hidden = false;
      } else {
        badge.hidden = true;
      }
      renderDetailSelector();
      if (state.view === "queue") renderQueueView();
    } catch (err) {
      toast(`Không tải được hàng chờ duyệt: ${err.message}`, "error");
    }
  }

  function renderModeBanner() {
    const banner = document.getElementById("mode-banner");
    clearNode(banner);
    if (state.meta.llm_mode === "live") {
      banner.appendChild(
        el("strong", { text: "Chế độ AI thực (LLM_MODE=live): " })
      );
      banner.appendChild(
        document.createTextNode(
          "Hỗ trợ đọc hóa đơn XML (QĐ-1450) và PDF scan bằng Vision AI, tự động phân loại tài khoản TT133 và kiểm toán chéo đa model."
        )
      );
    } else {
      banner.appendChild(
        el("strong", { text: "Chế độ Demo (LLM_MODE=replay): " })
      );
      banner.appendChild(
        document.createTextNode(
          "Hãy dùng các hóa đơn mẫu Synthetic bên dưới để trải nghiệm trọn vẹn quy trình AI và đối chiếu ngân sách."
        )
      );
    }
  }

  function renderUploadSelectors() {
    const deptSelect = document.getElementById("upload-dept");
    const prev = deptSelect.value;
    clearNode(deptSelect);
    deptSelect.appendChild(
      el("option", { value: "", text: "— Để trống (không đối chiếu ngân sách) —" })
    );
    for (const dept of state.meta.departments || []) {
      deptSelect.appendChild(el("option", { value: dept, text: dept }));
    }
    if ([...(state.meta.departments || [])].includes(prev)) {
      deptSelect.value = prev;
    }

    const chipGrid = document.getElementById("sample-chips");
    clearNode(chipGrid);
    const samples = state.meta.sample_files || [];
    if (!samples.length) {
      chipGrid.appendChild(el("span", { class: "empty-inline", text: "Chưa có corpus mẫu trên server." }));
      return;
    }
    for (const name of samples) {
      const selected = state.selectedSamples.has(name);
      const chip = el("button", {
        type: "button",
        class: selected ? "sample-chip is-selected" : "sample-chip",
        text: name,
        "aria-pressed": String(selected),
        onClick: () => {
          if (state.selectedSamples.has(name)) state.selectedSamples.delete(name);
          else state.selectedSamples.add(name);
          renderUploadSelectors();
        },
      });
      chipGrid.appendChild(chip);
    }
    document.getElementById("run-samples-btn").disabled = state.selectedSamples.size === 0;
  }

  function renderSelectedFiles() {
    const wrap = document.getElementById("selected-files-wrap");
    const list = document.getElementById("selected-files-list");
    const submitBtn = document.getElementById("submit-upload-btn");
    clearNode(list);

    if (!state.selectedFiles.length) {
      wrap.hidden = true;
      submitBtn.disabled = true;
      return;
    }
    wrap.hidden = false;
    submitBtn.disabled = false;

    state.selectedFiles.forEach((file, idx) => {
      const kb = Math.max(1, Math.round(file.size / 1024));
      list.appendChild(
        el("li", { class: "file-chip" }, [
          el("span", { text: `${file.name} (${kb} KB)` }),
          el("button", {
            type: "button",
            class: "file-chip-remove",
            "aria-label": `Bỏ file ${file.name}`,
            text: "×",
            onClick: () => {
              state.selectedFiles.splice(idx, 1);
              renderSelectedFiles();
            },
          }),
        ])
      );
    });
  }

  function addFilesToSelection(fileList) {
    const incoming = Array.from(fileList || []);
    const seen = new Set(state.selectedFiles.map((f) => `${f.name}:${f.size}`));
    for (const file of incoming) {
      const ext = file.name.toLowerCase();
      if (!ext.endsWith(".xml") && !ext.endsWith(".pdf")) {
        toast(`Bỏ qua "${file.name}": chỉ hỗ trợ file .xml hoặc .pdf.`, "error");
        continue;
      }
      const key = `${file.name}:${file.size}`;
      if (!seen.has(key)) {
        state.selectedFiles.push(file);
        seen.add(key);
      }
    }
    renderSelectedFiles();
  }

  function buildKpiCard(label, value) {
    return el("div", { class: "kpi-card" }, [
      el("div", { class: "kpi-label", text: label }),
      el("div", { class: "kpi-value", text: value }),
    ]);
  }

  function renderBatchStatusCard(summary, { running = false } = {}) {
    const card = document.getElementById("batch-progress-card");
    const title = document.getElementById("batch-progress-title");
    const meta = document.getElementById("batch-progress-meta");
    const badge = document.getElementById("batch-status-badge");
    const fill = document.getElementById("batch-progress-fill");
    const kpiGrid = document.getElementById("batch-kpi-grid");
    const ctaBox = document.getElementById("batch-cta-box");

    card.hidden = false;
    const status = summary.status || "running";
    const persisted = Number(summary.persisted || 0);
    const posted = Number(summary.posted || 0);
    const pending = Number(summary.pending_approval || 0);

    meta.textContent = `Mã lô ${summary.batch_id || "—"} · đã lưu ${persisted} · tự động hạch toán ${posted} · chờ duyệt ${pending}`;
    badge.textContent = status;

    if (running) {
      title.textContent = "Đang trích xuất & kiểm tra hóa đơn…";
      badge.className = "badge badge-info";
      fill.className = "progress-bar-fill is-indeterminate";
      kpiGrid.hidden = true;
      ctaBox.hidden = true;
      return;
    }

    fill.className = "progress-bar-fill";
    if (status === "failed") {
      title.textContent = "Xử lý lô hóa đơn thất bại";
      badge.className = "badge badge-critical";
    } else if (status === "timeout") {
      title.textContent = "Lô vẫn đang xử lý nền";
      badge.className = "badge badge-warn";
    } else {
      title.textContent = "Hoàn tất xử lý lô hóa đơn";
      badge.className = "badge badge-ok";
    }

    clearNode(kpiGrid);
    kpiGrid.hidden = false;
    kpiGrid.appendChild(buildKpiCard("Đã lưu vào hệ thống", String(persisted)));
    kpiGrid.appendChild(buildKpiCard("Tự động hạch toán", String(posted)));
    kpiGrid.appendChild(buildKpiCard("Cần người duyệt", String(pending)));

    clearNode(ctaBox);
    if (pending > 0) {
      ctaBox.hidden = false;
      ctaBox.appendChild(
        el("div", {
          text: `Có ${pending} hóa đơn có cảnh báo hoặc vượt ngân sách đang chờ xác nhận.`,
        })
      );
      ctaBox.appendChild(
        el("button", {
          type: "button",
          class: "btn btn-primary",
          text: "Mở Hàng chờ duyệt ngay →",
          onClick: () => switchView("queue"),
        })
      );
    } else if (posted > 0) {
      ctaBox.hidden = false;
      ctaBox.appendChild(
        el("div", {
          text: `Tất cả ${posted} hóa đơn đều hợp lệ và đã tự động hạch toán xong.`,
        })
      );
      ctaBox.appendChild(
        el("button", {
          type: "button",
          class: "btn btn-secondary",
          text: "Xem Báo cáo ngay →",
          onClick: () => switchView("reports"),
        })
      );
    } else if (status === "completed" && persisted === 0) {
      ctaBox.hidden = false;
      ctaBox.appendChild(
        el("div", {
          text: "Không có hóa đơn mới nào được lưu (có thể do trùng số hóa đơn hoặc trích xuất lỗi).",
        })
      );
    } else {
      ctaBox.hidden = true;
    }
  }

  async function submitBatchFiles(fileItems) {
    if (!fileItems.length) return;
    const dept = document.getElementById("upload-dept").value;
    const formData = new FormData();
    if (dept) formData.append("department", dept);
    for (const item of fileItems) {
      formData.append("files", item.blob, item.name);
    }

    const uploadBtn = document.getElementById("submit-upload-btn");
    const samplesBtn = document.getElementById("run-samples-btn");
    uploadBtn.disabled = true;
    samplesBtn.disabled = true;

    try {
      const started = await apiJson("/batches", { method: "POST", body: formData });
      let summary = { batch_id: started.batch_id, status: "running", persisted: 0, posted: 0, pending_approval: 0 };
      renderBatchStatusCard(summary, { running: true });

      const deadline = Date.now() + 120_000;
      while (Date.now() < deadline) {
        summary = await apiJson(`/batches/${encodeURIComponent(started.batch_id)}`);
        if (summary.status === "completed" || summary.status === "failed") {
          break;
        }
        renderBatchStatusCard(summary, { running: true });
        await new Promise((resolve) => window.setTimeout(resolve, 600));
      }

      if (summary.status !== "completed" && summary.status !== "failed") {
        summary = { ...summary, status: "timeout" };
      }
      state.lastBatch = summary;
      renderBatchStatusCard(summary, { running: false });
      await refreshPendingApprovals();

      if (summary.status === "completed") {
        toast("Xử lý lô hóa đơn hoàn tất.", "success");
      } else {
        toast("Lô hóa đơn chưa hoàn tất hoặc gặp lỗi.", "error");
      }
    } catch (err) {
      toast(`Tải lên thất bại: ${err.message}`, "error");
    } finally {
      uploadBtn.disabled = state.selectedFiles.length === 0;
      samplesBtn.disabled = state.selectedSamples.size === 0;
    }
  }

  async function runSelectedSamples() {
    const names = Array.from(state.selectedSamples);
    if (!names.length) return;
    try {
      const fetched = await Promise.all(
        names.map(async (name) => {
          const res = await fetch(`/samples/${encodeURIComponent(name)}`);
          if (!res.ok) throw new Error(`Không tải được mẫu ${name}`);
          const blob = await res.blob();
          return { name, blob };
        })
      );
      await submitBatchFiles(fetched);
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function renderQueueView() {
    const kpiGrid = document.getElementById("queue-kpi-grid");
    const pillsWrap = document.getElementById("queue-dept-pills");
    const tbody = document.getElementById("queue-table-body");
    const tableWrap = document.getElementById("queue-table-wrapper");
    const emptyBox = document.getElementById("queue-empty");

    const rows = state.pendingRows;
    const totalAmount = rows.reduce((acc, r) => acc + (Number(r.total_amount) || 0), 0);
    const budgetFlagCount = rows.filter((r) =>
      (r.flag_codes || []).includes("BUDGET_BREACH")
    ).length;

    clearNode(kpiGrid);
    kpiGrid.appendChild(buildKpiCard("Tổng đang chờ duyệt", String(rows.length)));
    kpiGrid.appendChild(buildKpiCard("Tổng giá trị chờ duyệt", formatVnd(totalAmount)));
    kpiGrid.appendChild(buildKpiCard("Hóa đơn vượt ngân sách", String(budgetFlagCount)));

    const depts = ["ALL", ...new Set(rows.map((r) => r.department || "KHÁC"))];
    if (!depts.includes(state.queueDept)) state.queueDept = "ALL";
    clearNode(pillsWrap);
    for (const d of depts) {
      pillsWrap.appendChild(
        el("button", {
          type: "button",
          class: state.queueDept === d ? "pill-btn is-active" : "pill-btn",
          text: d === "ALL" ? "Tất cả phòng ban" : d,
          onClick: () => {
            state.queueDept = d;
            renderQueueView();
          },
        })
      );
    }

    const q = state.queueSearch.trim().toLowerCase();
    const filtered = rows.filter((r) => {
      const deptVal = r.department || "KHÁC";
      if (state.queueDept !== "ALL" && deptVal !== state.queueDept) return false;
      if (!q) return true;
      const haystack = [
        r.file_name,
        r.invoice_number,
        r.seller_name,
        r.seller_tax_code,
        r.first_item,
        r.department,
        ...(r.flag_codes || []),
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return haystack.includes(q);
    });

    clearNode(tbody);
    if (!filtered.length) {
      tableWrap.hidden = true;
      emptyBox.hidden = false;
      return;
    }

    tableWrap.hidden = false;
    emptyBox.hidden = true;

    for (const row of filtered) {
      const badges = (row.flag_codes || []).map((code) =>
        el("span", {
          class: code === "BUDGET_BREACH" || code.includes("MISMATCH") || code.includes("INVALID")
            ? "badge badge-critical"
            : "badge badge-warn",
          text: code,
          title: FLAG_EXPLANATIONS_VI[code] || code,
        })
      );

      const tr = el("tr", {}, [
        el("td", { dataset: { label: "Hóa đơn & File" } }, [
          el("div", { class: "cell-primary", text: `Số ${row.invoice_number || "—"}` }),
          el("div", { class: "cell-secondary", text: row.file_name || row.invoice_id }),
        ]),
        el("td", { dataset: { label: "Nhà cung cấp" } }, [
          el("div", { class: "cell-primary", text: row.seller_name || "—" }),
          el("div", {
            class: "cell-secondary",
            text: row.seller_tax_code ? `MST ${row.seller_tax_code}` : "—",
          }),
        ]),
        el("td", { dataset: { label: "Nội dung chính" }, text: row.first_item || "—" }),
        el("td", { class: "num-col", dataset: { label: "Tổng tiền" }, text: formatVnd(row.total_amount) }),
        el("td", { dataset: { label: "Ngày & Phòng ban" } }, [
          el("div", { class: "cell-primary", text: formatDepartment(row.department, row.flag_codes) }),
          el("div", { class: "cell-secondary", text: row.issue_date || "—" }),
        ]),
        el("td", { dataset: { label: "Cảnh báo" } }, [
          el("div", { class: "badge-group" }, badges.length ? badges : [el("span", { text: "—" })]),
        ]),
        el("td", { dataset: { label: "Thao tác" } }, [
          el("button", {
            type: "button",
            class: "btn btn-primary btn-sm",
            text: "Xem & duyệt →",
            onClick: () => {
              state.selectedInvoiceId = row.invoice_id;
              switchView("detail");
            },
          }),
        ]),
      ]);
      tbody.appendChild(tr);
    }
  }

  function renderDetailSelector() {
    const select = document.getElementById("detail-select");
    clearNode(select);
    if (!state.pendingRows.length) {
      select.appendChild(el("option", { value: "", text: "— Không có hóa đơn đang chờ duyệt —" }));
      return;
    }
    const ids = state.pendingRows.map((r) => String(r.invoice_id));
    if (!state.selectedInvoiceId || !ids.includes(state.selectedInvoiceId)) {
      if (!document.getElementById("detail-manual-id").value.trim()) {
        state.selectedInvoiceId = ids[0];
      }
    }
    for (const row of state.pendingRows) {
      select.appendChild(
        el("option", { value: row.invoice_id, text: invoiceLabel(row) })
      );
    }
    if (ids.includes(state.selectedInvoiceId)) {
      select.value = state.selectedInvoiceId;
    }
  }

  async function loadDetailView() {
    renderDetailSelector();
    const emptyBox = document.getElementById("detail-empty");
    const layout = document.getElementById("detail-layout");
    const targetId = state.selectedInvoiceId;

    if (!targetId) {
      emptyBox.hidden = false;
      layout.hidden = true;
      return;
    }

    try {
      const detail = await apiJson(`/approvals/${encodeURIComponent(targetId)}`);
      emptyBox.hidden = true;
      layout.hidden = false;
      renderDetailData(detail);
    } catch (err) {
      emptyBox.hidden = false;
      layout.hidden = true;
      toast(`Không tải được chi tiết hóa đơn: ${err.message}`, "error");
    }
  }

  function renderDetailData(detail) {
    const payload = detail.interrupt_payload || {};
    const invoice = payload.invoice || {};
    const flags = Array.isArray(payload.flags) ? payload.flags : [];
    const suggestions = Array.isArray(payload.suggestions) ? payload.suggestions : [];

    const decidedBanner = document.getElementById("detail-decided-banner");
    const submitBtn = document.getElementById("submit-decision-btn");
    const resultBox = document.getElementById("decision-result-box");
    resultBox.hidden = true;

    if (detail.decision) {
      decidedBanner.hidden = false;
      decidedBanner.textContent = `Hóa đơn này đã được quyết định trước đó: ${detail.decision}.`;
      submitBtn.disabled = true;
    } else {
      decidedBanner.hidden = true;
      submitBtn.disabled = false;
    }

    const kpiGrid = document.getElementById("detail-kpi-grid");
    clearNode(kpiGrid);
    kpiGrid.appendChild(buildKpiCard("Số hóa đơn", invoice.invoice_number || "—"));
    kpiGrid.appendChild(buildKpiCard("Tổng thanh toán", formatVnd(invoice.total_amount)));
    kpiGrid.appendChild(buildKpiCard("Ngày lập", invoice.issue_date || "—"));

    const sourcePath = String(invoice.source_path || "");
    const fileName = sourcePath ? sourcePath.split(/[\\/]/).pop() : "—";
    const metaGrid = document.getElementById("detail-meta-grid");
    clearNode(metaGrid);
    const flagCodes = flags.map((f) => f && f.code).filter(Boolean);
    const metaFields = [
      ["Tên file", fileName],
      ["Nhà cung cấp", invoice.seller_name || "—"],
      ["MST người bán", invoice.seller_tax_code || "—"],
      ["Phòng ban", formatDepartment(invoice.department, flagCodes)],
      ["Danh mục TT133", invoice.category || "—"],
      ["Ký hiệu", invoice.invoice_series || "—"],
      ["Mã hệ thống", detail.invoice_id || "—"],
    ];
    for (const [label, val] of metaFields) {
      metaGrid.appendChild(
        el("div", { class: "meta-item" }, [
          el("dt", { text: label }),
          el("dd", { text: String(val) }),
        ])
      );
    }

    const lines = Array.isArray(invoice.lines) ? invoice.lines : [];
    const linesWrap = document.getElementById("detail-lines-wrapper");
    const linesEmpty = document.getElementById("detail-lines-empty");
    const linesBody = document.getElementById("detail-lines-body");
    clearNode(linesBody);

    if (!lines.length) {
      linesWrap.hidden = true;
      linesEmpty.hidden = false;
    } else {
      linesWrap.hidden = false;
      linesEmpty.hidden = true;
      for (const line of lines) {
        linesBody.appendChild(
          el("tr", {}, [
            el("td", { dataset: { label: "Mô tả" }, text: line.description || "—" }),
            el("td", { dataset: { label: "ĐVT" }, text: line.unit || "—" }),
            el("td", { class: "num-col", dataset: { label: "SL" }, text: line.quantity ?? "—" }),
            el("td", { class: "num-col", dataset: { label: "Đơn giá" }, text: formatVnd(line.unit_price) }),
            el("td", { class: "num-col", dataset: { label: "Thành tiền" }, text: formatVnd(line.amount) }),
          ])
        );
      }
    }

    const flagsList = document.getElementById("detail-flags-list");
    clearNode(flagsList);
    if (!flags.length) {
      flagsList.appendChild(el("div", { class: "empty-inline", text: "Không có cảnh báo chi tiết." }));
    } else {
      for (const f of flags) {
        const code = String(f.code || "");
        const explanation = FLAG_EXPLANATIONS_VI[code] || "Cảnh báo kiểm tra từ hệ thống.";
        flagsList.appendChild(
          el("div", { class: "flag-item" }, [
            el("div", { class: "flag-item-head" }, [
              el("span", { class: "flag-code", text: code }),
              el("span", { class: severityBadgeClass(f.severity), text: f.severity || "info" }),
            ]),
            el("div", { class: "flag-desc", text: explanation }),
            f.detail
              ? el("div", {
                  class: "flag-detail",
                  text: typeof f.detail === "string" ? f.detail : JSON.stringify(f.detail),
                })
              : null,
          ])
        );
      }
    }

    const sugCard = document.getElementById("detail-suggestions-card");
    const sugList = document.getElementById("detail-suggestions-list");
    clearNode(sugList);
    if (suggestions.length) {
      sugCard.hidden = false;
      for (const s of suggestions) {
        sugList.appendChild(
          el("div", {
            class: "flag-item",
            text: `${s.decision || "—"} (${s.decided_by || "—"}): ${s.reason || "Không có ghi chú"}`,
          })
        );
      }
    } else {
      sugCard.hidden = true;
    }

    document.getElementById("detail-json-pre").textContent = JSON.stringify(invoice, null, 2);
  }

  async function submitDecisionForm(event) {
    event.preventDefault();
    if (!state.selectedInvoiceId) return;
    const decidedBy = document.getElementById("decided-by").value.trim();
    const reason = document.getElementById("decision-reason").value.trim();
    const checked = document.querySelector('input[name="decision"]:checked');
    const decision = checked ? checked.value : "approved";

    if (!decidedBy) {
      toast("Vui lòng nhập tên người duyệt.", "error");
      return;
    }

    const submitBtn = document.getElementById("submit-decision-btn");
    submitBtn.disabled = true;

    try {
      const res = await apiJson(
        `/approvals/${encodeURIComponent(state.selectedInvoiceId)}/decision`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            decision,
            decided_by: decidedBy,
            reason: reason || null,
          }),
        }
      );

      const box = document.getElementById("decision-result-box");
      clearNode(box);
      box.hidden = false;
      box.appendChild(
        el("div", {
          text: res.entry_id
            ? `Đã ghi nhận "${res.decision}" và hạch toán bút toán ${res.entry_id}.`
            : `Đã ghi nhận quyết định "${res.decision}".`,
        })
      );

      await refreshPendingApprovals();
      if (state.pendingRows.length > 0) {
        const nextRow = state.pendingRows[0];
        box.appendChild(
          el("button", {
            type: "button",
            class: "btn btn-secondary btn-sm",
            style: "margin-top: 8px;",
            text: "Mở hóa đơn chờ tiếp theo →",
            onClick: () => {
              state.selectedInvoiceId = nextRow.invoice_id;
              loadDetailView();
            },
          })
        );
      }
      toast("Đã lưu quyết định phê duyệt.", "success");
    } catch (err) {
      submitBtn.disabled = false;
      toast(`Gửi quyết định thất bại: ${err.message}`, "error");
    }
  }

  function renderPeriodChips() {
    const row = document.getElementById("report-period-chips");
    clearNode(row);
    const now = new Date();
    const currentMonth = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
    const presets = Array.from(new Set(["2026-07", "2026-03", currentMonth]));
    for (const period of presets) {
      row.appendChild(
        el("button", {
          type: "button",
          class: state.reportPeriod === period ? "pill-btn is-active" : "pill-btn",
          text: `Kỳ ${period}`,
          onClick: () => {
            state.reportPeriod = period;
            document.getElementById("report-period-input").value = period;
            loadReportsView();
          },
        })
      );
    }
  }

  function renderGroupedSvgChart(container, rows) {
    clearNode(container);
    if (!rows.length) return;
    const width = 560;
    const height = 220;
    const padL = 44;
    const padR = 16;
    const padT = 20;
    const padB = 34;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;
    const maxVal = Math.max(
      1,
      ...rows.flatMap((r) => [Number(r.amount_limit) || 0, Number(r.consumed) || 0])
    );

    const svg = svgEl("svg", { viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": "Biểu đồ hạn mức và đã dùng" });
    svg.appendChild(
      svgEl("line", { x1: padL, y1: padT + plotH, x2: width - padR, y2: padT + plotH, stroke: "#CBD5E1" })
    );

    const groupW = plotW / rows.length;
    const barW = Math.min(26, Math.max(12, groupW * 0.28));

    rows.forEach((r, idx) => {
      const limitVal = Number(r.amount_limit) || 0;
      const usedVal = Number(r.consumed) || 0;
      const cx = padL + groupW * idx + groupW / 2;
      const hLimit = (limitVal / maxVal) * plotH;
      const hUsed = (usedVal / maxVal) * plotH;

      svg.appendChild(
        svgEl("rect", {
          x: cx - barW - 2,
          y: padT + plotH - hLimit,
          width: barW,
          height: Math.max(2, hLimit),
          rx: 4,
          fill: "#CBD5E1",
        })
      );
      svg.appendChild(
        svgEl("rect", {
          x: cx + 2,
          y: padT + plotH - hUsed,
          width: barW,
          height: Math.max(2, hUsed),
          rx: 4,
          fill: usedVal > limitVal ? "#DC2626" : "#2563EB",
        })
      );
      const label = svgEl("text", {
        x: cx,
        y: height - 10,
        "text-anchor": "middle",
        "font-size": "11",
        fill: "#475569",
      });
      label.textContent = r.department_code || "";
      svg.appendChild(label);
    });

    container.appendChild(svg);
  }

  function renderHorizontalBarSvg(container, items, labelKey, valueKey, fillColor) {
    clearNode(container);
    if (!items.length) return;
    const width = 560;
    const rowH = 30;
    const height = Math.max(80, items.length * rowH + 20);
    const padL = 168;
    const padR = 54;
    const plotW = width - padL - padR;
    const maxVal = Math.max(1, ...items.map((x) => Number(x[valueKey]) || 0));

    const svg = svgEl("svg", { viewBox: `0 0 ${width} ${height}`, role: "img" });
    items.forEach((item, idx) => {
      const y = 12 + idx * rowH;
      const val = Number(item[valueKey]) || 0;
      const w = Math.max(4, (val / maxVal) * plotW);

      const name = svgEl("text", {
        x: 4,
        y: y + 14,
        "font-size": "11",
        fill: "#334155",
      });
      name.textContent = String(item[labelKey] || "—").slice(0, 24);
      svg.appendChild(name);

      svg.appendChild(
        svgEl("rect", {
          x: padL,
          y: y + 3,
          width: w,
          height: 15,
          rx: 4,
          fill: fillColor,
        })
      );

      const num = svgEl("text", {
        x: padL + w + 8,
        y: y + 14,
        "font-size": "11",
        "font-weight": "700",
        fill: "#0F172A",
      });
      num.textContent = String(val);
      svg.appendChild(num);
    });

    container.appendChild(svg);
  }

  async function loadReportsView() {
    renderPeriodChips();
    const period = state.reportPeriod;
    try {
      const [note, budgets, flags, posting, cost] = await Promise.all([
        apiJson(`/reports/commentary?period=${encodeURIComponent(period)}`),
        apiJson(`/reports/budgets?period=${encodeURIComponent(period)}`),
        apiJson("/reports/flags"),
        apiJson("/reports/posting"),
        apiJson("/reports/cost"),
      ]);

      document.getElementById("report-commentary-source").textContent = `Nguồn: ${note.source || "template"}`;
      document.getElementById("report-commentary-period").textContent = `Kỳ ${note.period || period}`;
      document.getElementById("report-commentary-summary").textContent = note.summary || "Không có nhận xét.";
      const obsList = document.getElementById("report-commentary-list");
      clearNode(obsList);
      for (const line of note.observations || []) {
        obsList.appendChild(el("li", { text: line }));
      }

      const totalLimit = budgets.reduce((s, r) => s + (Number(r.amount_limit) || 0), 0);
      const totalUsed = budgets.reduce((s, r) => s + (Number(r.consumed) || 0), 0);
      const totalEntries = posting.reduce((s, r) => s + (Number(r.entries) || 0), 0);

      const reportKpi = document.getElementById("report-kpi-grid");
      clearNode(reportKpi);
      reportKpi.appendChild(buildKpiCard(`Tổng hạn mức (${period})`, formatVnd(totalLimit)));
      reportKpi.appendChild(buildKpiCard(`Đã sử dụng (${period})`, formatVnd(totalUsed)));
      reportKpi.appendChild(buildKpiCard("Tổng bút toán đã ghi sổ", String(totalEntries)));
      reportKpi.appendChild(buildKpiCard("Chi phí LLM thực / shadow", `$${cost.cost_usd || 0} / $${cost.shadow_cost_usd || 0}`));

      const budgetBars = document.getElementById("budget-bars");
      clearNode(budgetBars);
      const budgetTbody = document.getElementById("budget-table-body");
      clearNode(budgetTbody);

      if (!budgets.length) {
        budgetBars.appendChild(
          el("div", {
            class: "empty-inline",
            text: `Chưa có cấu hình ngân sách cho kỳ ${period}. Hãy chọn kỳ 2026-07 hoặc seed thêm ngân sách.`,
          })
        );
      } else {
        for (const row of budgets) {
          const limit = Number(row.amount_limit) || 0;
          const used = Number(row.consumed) || 0;
          const pct = limit > 0 ? (used / limit) * 100 : 0;
          const fillCls = pct > 100 ? "budget-fill is-over" : pct >= 80 ? "budget-fill is-warn" : "budget-fill";

          budgetBars.appendChild(
            el("div", { class: "budget-bar-row" }, [
              el("div", { class: "budget-bar-head" }, [
                el("span", { text: `${row.department_code} (${formatCompactVnd(used)} / ${formatCompactVnd(limit)})` }),
                el("span", { text: `${pct.toFixed(1)}%` }),
              ]),
              el("div", { class: "budget-track" }, [
                el("div", {
                  class: fillCls,
                  style: `width: ${Math.min(100, Math.max(0, pct))}%`,
                }),
              ]),
            ])
          );

          budgetTbody.appendChild(
            el("tr", {}, [
              el("td", { dataset: { label: "Phòng ban" }, text: row.department_code || "—" }),
              el("td", { class: "num-col", dataset: { label: "Hạn mức" }, text: formatVnd(row.amount_limit) }),
              el("td", { class: "num-col", dataset: { label: "Đã dùng" }, text: formatVnd(row.consumed) }),
              el("td", { class: "num-col", dataset: { label: "Còn lại" }, text: formatVnd(row.remaining) }),
              el("td", { class: "num-col", dataset: { label: "Tỷ lệ" }, text: `${pct.toFixed(1)}%` }),
            ])
          );
        }
      }
      renderGroupedSvgChart(document.getElementById("budget-chart-wrap"), budgets);

      const flagTbody = document.getElementById("flag-table-body");
      clearNode(flagTbody);
      renderHorizontalBarSvg(document.getElementById("flag-chart-wrap"), flags.slice(0, 8), "code", "total", "#D97706");
      for (const f of flags) {
        flagTbody.appendChild(
          el("tr", {}, [
            el("td", { dataset: { label: "Mã cảnh báo" }, text: f.code || "—" }),
            el("td", { dataset: { label: "Mức độ" } }, [
              el("span", { class: severityBadgeClass(f.severity), text: f.severity || "info" }),
            ]),
            el("td", { class: "num-col", dataset: { label: "Đang mở" }, text: String(f.open_count ?? 0) }),
            el("td", { class: "num-col", dataset: { label: "Tổng" }, text: String(f.total ?? 0) }),
          ])
        );
      }

      const postingBars = document.getElementById("posting-bars");
      clearNode(postingBars);
      if (!posting.length) {
        postingBars.appendChild(el("div", { class: "empty-inline", text: "Chưa có bút toán nào được ghi sổ." }));
      } else {
        for (const p of posting) {
          const pct = totalEntries > 0 ? ((Number(p.entries) || 0) / totalEntries) * 100 : 0;
          const label = POSTING_LABELS_VI[p.posting_authority] || p.posting_authority;
          postingBars.appendChild(
            el("div", { class: "budget-bar-row" }, [
              el("div", { class: "budget-bar-head" }, [
                el("span", { text: label }),
                el("span", { text: `${p.entries} bút toán (${pct.toFixed(1)}%)` }),
              ]),
              el("div", { class: "budget-track" }, [
                el("div", { class: "budget-fill", style: `width: ${pct}%` }),
              ]),
            ])
          );
        }
      }

      const costGrid = document.getElementById("cost-meta-grid");
      clearNode(costGrid);
      const costItems = [
        ["Tổng số lượt gọi LLM", String(cost.calls ?? 0)],
        ["Số lượt thành công", String(cost.succeeded ?? 0)],
        ["Chi phí thực (Free Tier)", `$${cost.cost_usd ?? "0"}`],
        ["Shadow cost ước tính", `$${cost.shadow_cost_usd ?? "0"}`],
      ];
      for (const [k, v] of costItems) {
        costGrid.appendChild(
          el("div", { class: "meta-item" }, [el("dt", { text: k }), el("dd", { text: v })])
        );
      }
    } catch (err) {
      toast(`Không tải được báo cáo: ${err.message}`, "error");
    }
  }

  function bindEvents() {
    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.addEventListener("click", () => switchView(btn.dataset.view));
    });

    document.getElementById("menu-toggle").addEventListener("click", () => {
      const isOpen = document.getElementById("sidebar").classList.contains("is-open");
      setDrawerOpen(!isOpen);
    });
    document.getElementById("sidebar-backdrop").addEventListener("click", () => setDrawerOpen(false));

    document.getElementById("refresh-all-btn").addEventListener("click", async () => {
      await Promise.all([refreshStatusAndMeta(), refreshPendingApprovals()]);
      if (state.view === "reports") await loadReportsView();
      if (state.view === "detail") await loadDetailView();
      toast("Đã làm mới dữ liệu.", "success");
    });

    const dropzone = document.getElementById("dropzone");
    const fileInput = document.getElementById("file-input");

    dropzone.addEventListener("click", () => fileInput.click());
    dropzone.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        fileInput.click();
      }
    });
    dropzone.addEventListener("dragover", (e) => {
      e.preventDefault();
      dropzone.classList.add("is-dragover");
    });
    dropzone.addEventListener("dragleave", () => dropzone.classList.remove("is-dragover"));
    dropzone.addEventListener("drop", (e) => {
      e.preventDefault();
      dropzone.classList.remove("is-dragover");
      addFilesToSelection(e.dataTransfer.files);
    });
    fileInput.addEventListener("change", () => {
      addFilesToSelection(fileInput.files);
      fileInput.value = "";
    });

    document.getElementById("clear-files-btn").addEventListener("click", () => {
      state.selectedFiles = [];
      renderSelectedFiles();
    });

    document.getElementById("upload-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const items = state.selectedFiles.map((f) => ({ name: f.name, blob: f }));
      await submitBatchFiles(items);
    });

    document.getElementById("run-samples-btn").addEventListener("click", runSelectedSamples);

    document.getElementById("queue-refresh-btn").addEventListener("click", refreshPendingApprovals);
    document.getElementById("queue-go-upload").addEventListener("click", () => switchView("upload"));
    document.getElementById("queue-search").addEventListener("input", (e) => {
      state.queueSearch = e.target.value;
      renderQueueView();
    });

    document.getElementById("detail-select").addEventListener("change", (e) => {
      state.selectedInvoiceId = e.target.value;
      document.getElementById("detail-manual-id").value = "";
      loadDetailView();
    });
    document.getElementById("detail-load-manual-btn").addEventListener("click", () => {
      const val = document.getElementById("detail-manual-id").value.trim();
      if (!val) return;
      state.selectedInvoiceId = val;
      loadDetailView();
    });
    document.getElementById("detail-empty-go-queue").addEventListener("click", () => switchView("queue"));
    document.getElementById("detail-back-queue").addEventListener("click", () => switchView("queue"));
    document.getElementById("detail-go-reports").addEventListener("click", () => switchView("reports"));
    document.getElementById("decision-form").addEventListener("submit", submitDecisionForm);

    document.getElementById("report-period-form").addEventListener("submit", (e) => {
      e.preventDefault();
      const val = document.getElementById("report-period-input").value.trim();
      if (val) {
        state.reportPeriod = val;
        loadReportsView();
      }
    });

    window.addEventListener("hashchange", () => {
      const hashView = window.location.hash.replace(/^#/, "");
      if (VIEW_TITLES[hashView] && hashView !== state.view) {
        switchView(hashView, { skipHash: true });
      }
    });
  }

  async function init() {
    bindEvents();
    const initialView = window.location.hash.replace(/^#/, "");
    await Promise.all([refreshStatusAndMeta(), refreshPendingApprovals()]);
    switchView(VIEW_TITLES[initialView] ? initialView : "upload", { skipHash: true });
  }

  document.addEventListener("DOMContentLoaded", init);
})();
