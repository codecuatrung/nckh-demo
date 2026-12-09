/** Các màn hình nghiệp vụ kho, lập kế hoạch & phân tích khoa học (Gói B + Gói A theo Đề cương ĐHYTCC). */

import { actualColor, bandFill, createForecastChart, forecastColor } from "/forecast-chart.js";
import { apiDelete, apiDownloadPost, apiGet, apiPost, apiPut, apiUploadBinary } from "/js/api.js";
import { createBudgetComparisonChart, createItemRiskChart } from "/js/charts.js";
import {
  badge,
  card,
  csvButton,
  dataTable,
  el,
  emptyState,
  format,
  formatDate,
  formatDateTime,
  icon,
  itemLink,
  money,
  resultTable,
  statTile,
  toast,
} from "/js/ui.js";

const normalizeText = (v) =>
  String(v || "")
    .toLocaleLowerCase("vi")
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .replaceAll("đ", "d");

function createSensitivityChart(rows) {
  const wrap = el("div", { className: "chart" });
  const canvas = el("canvas", {
    role: "img",
    "aria-label": "Hình 3: Phân tích độ nhạy giá trị hết hạn theo mức dự phòng giữa ba phương án A, B, C.",
  });
  const readout = el("p", { className: "chart-readout" }, "Hình 3 · So sánh giá trị hết hạn (₫) theo mức tồn dự phòng của 3 phương án A, B, C.");
  wrap.append(canvas, readout);

  const ctx = canvas.getContext("2d");
  const series = [
    { key: "costA", label: "Phương án A (TB)", color: "#6c757d" },
    { key: "costB", label: "Phương án B (RF)", color: "#0d6efd" },
    { key: "costC", label: "Phương án C (Xét hạn dùng)", color: "#198754" },
  ];
  const maxVal = Math.max(1, ...rows.flatMap((r) => [r.costA, r.costB, r.costC]));

  function draw() {
    const { width, height } = canvas.getBoundingClientRect();
    if (!ctx || width < 100 || height === 0) return;
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);
    ctx.font = "11px Segoe UI, system-ui, sans-serif";

    const left = Math.max(60, ctx.measureText(money(maxVal)).width + 14);
    const right = width - 16;
    const top = 16;
    const bottom = height - 30;
    const stepX = rows.length > 1 ? (right - left) / (rows.length - 1) : 0;
    const x = (i) => left + i * stepX;
    const y = (v) => bottom - ((bottom - top) * v) / (maxVal * 1.1);

    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    for (let t = 0; t <= 4; t++) {
      const val = (maxVal * 1.1 * t) / 4;
      ctx.fillStyle = "#506477";
      ctx.fillText(format(Math.round(val)), left - 8, y(val));
      ctx.strokeStyle = "#e0e9e3";
      ctx.beginPath();
      ctx.moveTo(left, y(val));
      ctx.lineTo(right, y(val));
      ctx.stroke();
    }

    ctx.textAlign = "center";
    ctx.fillStyle = "#506477";
    rows.forEach((r, i) => ctx.fillText(`DP ${format(r.reserve)}`, x(i), height - 11));

    for (const s of series) {
      ctx.strokeStyle = s.color;
      ctx.lineWidth = s.key === "costC" ? 3 : 2;
      ctx.beginPath();
      rows.forEach((r, i) => {
        if (i === 0) ctx.moveTo(x(i), y(r[s.key]));
        else ctx.lineTo(x(i), y(r[s.key]));
      });
      ctx.stroke();
      ctx.fillStyle = s.color;
      rows.forEach((r, i) => {
        ctx.beginPath();
        ctx.arc(x(i), y(r[s.key]), 4, 0, Math.PI * 2);
        ctx.fill();
      });
    }
  }

  const observer = new ResizeObserver(draw);
  observer.observe(canvas);
  draw();
  return { chart: wrap, disconnect: () => observer.disconnect() };
}

function downloadReportBtn(label, iconName, variant, onDownload) {
  const btn = el(
    "button",
    { type: "button", className: `btn btn-sm btn-${variant}` },
    icon(iconName, "me-1"),
    label
  );
  btn.addEventListener("click", async () => {
    btn.disabled = true;
    try {
      await onDownload();
      toast(`Đã tải xuống: ${label}`);
    } catch (err) {
      toast(err.message, "danger");
    } finally {
      btn.disabled = false;
    }
  });
  return btn;
}

export function renderOverview(overview, ctx) {
  const { items, end, qualityTable, budgetSummary } = overview;
  const flagged = items.filter((i) => i.alerts > 0 || i.risk > 0 || i.riskLow > 0);
  const priorities = [...flagged].sort((a, b) => b.loss - a.loss || b.risk - a.risk || b.alerts - a.alerts);
  const totalAlerts = items.reduce((s, i) => s + i.alerts, 0);
  const totalLoss = items.reduce((s, i) => s + i.loss, 0);
  const riskItems = items.filter((i) => i.risk > 0).length;
  const healthyItems = items.length - flagged.length;
  const profile = ctx.getProfile?.() || {};
  const ds = ctx.getDataset();

  const heroExcelBtn = downloadReportBtn("Xuất Excel (Bảng 15.1–15.7)", "bi-file-earmark-excel", "light", () =>
    apiDownloadPost(`${ds}/reports/excel`, ctx.getConfigs(), `bao_cao_nckh_${ds.slice(0, 8)}.xlsx`)
  );
  const heroPdfBtn = downloadReportBtn("Phiếu dự trù PDF", "bi-file-earmark-pdf", "outline-light", () =>
    apiDownloadPost(`${ds}/reports/pdf`, ctx.getConfigs(), `phieu_de_xuat_${ds.slice(0, 8)}.pdf`)
  );

  // Executive Hero Banner
  const heroBanner = el(
    "section",
    { className: "ms-hero" },
    el(
      "div",
      { className: "d-flex flex-wrap align-items-center justify-content-between gap-3 position-relative", style: "z-index:1" },
      el(
        "div",
        {},
        el("div", { className: "ms-hero-kicker" }, icon("bi-activity"), `${profile.departmentName || "Khoa Dược · Vật tư Y tế"} · Chốt kỳ ${formatDate(end)}`),
        el("h2", { className: "ms-hero-title" }, profile.unitName || "Hệ thống Dự trù Kinh phí & Quản lý Vật tư Tiêu hao"),
        el(
          "p",
          { className: "ms-hero-sub" },
          `Đang theo dõi ${format(items.length)} mã vật tư với tổng giá trị tồn khả dụng ${money(budgetSummary?.totalStockValue || 0)}. ` +
            (flagged.length ? `Có ${format(flagged.length)} mã cần rà soát hạn dùng & tồn dư FEFO.` : "Toàn bộ vật tư trong ngưỡng an toàn.")
        ),
        el(
          "div",
          { className: "d-flex flex-wrap gap-2 mt-3" },
          el(
            "button",
            {
              type: "button",
              className: "btn btn-sm btn-warning fw-semibold",
              onClick: () => (ctx.hasPermission("datasets.manage") ? ctx.openNewItem() : ctx.openLogin()),
            },
            icon("bi-plus-circle", "me-1"),
            "Thêm vật tư mới"
          ),
          heroExcelBtn,
          heroPdfBtn,
          el("a", { href: "#input", className: "btn btn-sm btn-outline-light" }, icon("bi-cloud-arrow-up", "me-1"), "Nạp dữ liệu 5 bảng"),
          el("a", { href: "#usability", className: "btn btn-sm btn-outline-light" }, icon("bi-clipboard2-check", "me-1"), "Thử nghiệm SUS")
        )
      ),
      budgetSummary
        ? el(
            "div",
            { className: "ms-hero-stat text-end" },
            el("div", { className: "ms-hero-stat-label" }, "Dự trù kỳ tới · Phương án C"),
            el("div", { className: "ms-hero-stat-value mt-1" }, money(budgetSummary.budgetC)),
            el(
              "div",
              { className: "small mt-1", style: "color:#a7f3d0" },
              icon("bi-piggy-bank", "me-1"),
              budgetSummary.savingVsA >= 0
                ? `Tiết kiệm ${money(budgetSummary.savingVsA)} so với PA A`
                : `Chênh lệch ${money(Math.abs(budgetSummary.savingVsA))} so với PA A`
            )
          )
        : null
    )
  );

  const kpiRow = el(
    "div",
    { className: "row g-3 mb-3" },
    el(
      "div",
      { className: "col-6 col-xl-3" },
      statTile({
        label: "Tổng mã vật tư",
        value: format(items.length),
        iconName: "bi-box-seam",
        iconBg: "bg-primary-subtle text-primary",
        sub: `Giá trị tồn: ${money(budgetSummary?.totalStockValue || 0)}`,
      })
    ),
    el(
      "div",
      { className: "col-6 col-xl-3" },
      statTile({
        label: "Lô cận / quá hạn",
        value: format(totalAlerts),
        iconName: "bi-hourglass-split",
        iconBg: totalAlerts > 0 ? "bg-warning-subtle text-warning" : "bg-success-subtle text-success",
        sub: `${format(flagged.length)}/${format(items.length)} mã cần rà soát`,
      })
    ),
    el(
      "div",
      { className: "col-6 col-xl-3" },
      statTile({
        label: "Mã có nguy cơ tồn dư (CS)",
        value: format(riskItems),
        iconName: "bi-exclamation-triangle",
        iconBg: riskItems > 0 ? "bg-danger-subtle text-danger" : "bg-success-subtle text-success",
        sub: "Ước tính theo FEFO 3 kịch bản",
      })
    ),
    el(
      "div",
      { className: "col-6 col-xl-3" },
      statTile({
        label: "Giá trị tồn dư dự kiến",
        value: money(totalLoss),
        iconName: "bi-cash-coin",
        iconBg: totalLoss > 0 ? "bg-warning-subtle text-warning" : "bg-info-subtle text-info",
        sub: "Kịch bản nhu cầu cơ sở",
      })
    )
  );

  // 2 biểu đồ trực quan song song (Kinh phí A/B/C & Tồn kho vs Rủi ro)
  const disposers = [];
  let chartsRow = null;
  if (budgetSummary) {
    const bChart = createBudgetComparisonChart(budgetSummary);
    const rChart = createItemRiskChart(items);
    disposers.push(bChart.disconnect, rChart.disconnect);
    chartsRow = el(
      "div",
      { className: "row g-3 mb-3" },
      el(
        "div",
        { className: "col-lg-6" },
        card({
          title: "So sánh dự trù kinh phí nhập hàng kỳ tới (₫)",
          subtitle: `PA C khuyến nghị tiết kiệm ${money(Math.max(0, budgetSummary.savingVsA))} so với cách tính trung bình (PA A)`,
          body: bChart.chart,
        })
      ),
      el(
        "div",
        { className: "col-lg-6" },
        card({
          title: "Giá trị tồn kho & nguy cơ tồn dư theo mã vật tư",
          subtitle: "Thanh xám: giá trị tồn hiện có · Thanh đỏ: giá trị có nguy cơ hết hạn (kịch bản cơ sở)",
          body: rChart.chart,
        })
      )
    );
  }
  if (disposers.length) ctx.setDispose(() => disposers.forEach((fn) => fn()));

  const total = Math.max(items.length, 1);
  const statusCard = card({
    className: "mb-3",
    body: el(
      "div",
      {},
      el(
        "div",
        { className: "d-flex flex-wrap align-items-center justify-content-between gap-2 mb-2" },
        el("span", { className: "fw-semibold small" }, "Phân bố tình trạng hạn dùng toàn kho"),
        el(
          "div",
          { className: "d-flex flex-wrap gap-3 small text-muted" },
          el("span", {}, el("span", { className: "lm-dot lm-dot-good" }), `Thấp / an toàn: ${healthyItems}`),
          el("span", {}, el("span", { className: "lm-dot lm-dot-warn" }), `Trung bình: ${Math.max(0, flagged.length - riskItems)}`),
          el("span", {}, el("span", { className: "lm-dot lm-dot-danger" }), `Cao (tồn dư cơ sở): ${riskItems}`)
        )
      ),
      el(
        "div",
        { className: "lm-statusbar" },
        healthyItems > 0 ? el("div", { className: "lm-seg lm-seg-good", style: `width:${(healthyItems * 100) / total}%` }) : null,
        flagged.length - riskItems > 0
          ? el("div", { className: "lm-seg lm-seg-warn", style: `width:${((flagged.length - riskItems) * 100) / total}%` })
          : null,
        riskItems > 0 ? el("div", { className: "lm-seg lm-seg-danger", style: `width:${(riskItems * 100) / total}%` }) : null
      )
    ),
  });

  const searchInput = el("input", {
    type: "search",
    className: "form-control form-control-sm",
    placeholder: "Tìm mã hoặc tên vật tư…",
    style: "max-width: 230px",
  });
  const onlyAlertCheck = el("input", { type: "checkbox", className: "form-check-input", id: "ov-only-alert" });
  const countBadge = el("span", { className: "badge text-bg-light border" }, `${items.length}/${items.length} mã`);
  const tableHost = el("div");
  let visible = items;

  const csvHeaders = ["Mã", "Vật tư", "Nhóm nhu cầu", "Tồn khả dụng", "Chờ về", "Dự báo tuần tới", "Đề xuất PA C", "Dự trù PA C (₫)", "Tuần đủ dùng", "Lô cận/quá hạn", "Giá trị tồn dư (₫)"];
  const headers = ["Vật tư", "Nhóm nhu cầu", "Tồn khả dụng", "Dự báo", "Dự trù PA C", "Cảnh báo", "Thao tác"];

  function applyFilter() {
    const q = normalizeText(searchInput.value.trim());
    visible = (onlyAlertCheck.checked ? flagged : items).filter((i) => normalizeText(i.code + " " + i.name).includes(q));
    countBadge.textContent = `${visible.length}/${items.length} mã`;
    const rows = visible.map((item) => {
      const identity = el(
        "div",
        {},
        itemLink("lots", item.code, item.name),
        el(
          "div",
          { className: "text-muted small mono" },
          item.code + (item.pendingQty > 0 ? ` · chờ về +${format(item.pendingQty)}` : "")
        )
      );
      const grpBadge = item.forecastMode && item.forecastMode !== "random-forest"
        ? badge(item.forecastMode === "cold-start" ? "Mới · Khởi tạo" : `Tích lũy (${item.observedWeeks}/52t)`, "warning")
        : badge(item.demandGroup || "—", item.demandGroup === "Nhu cầu đều" ? "light" : "info");
      const alertLabel = item.risk > 0 ? `Cao · dư ${format(item.risk)}` : item.alerts ? `${format(item.alerts)} lô cận/quá hạn` : "Trung bình";
      const statusCell =
        item.alerts || item.risk || item.riskLow
          ? itemLink("expiry", item.code, badge(alertLabel, item.risk > 0 ? "danger" : "warning"))
          : badge("Thấp", "success");
      const budgetCell = el(
        "div",
        {},
        el("div", { className: "fw-semibold" }, money(item.budgetC)),
        el("div", { className: "text-muted small" }, `${format(item.suggestedC)} đv`)
      );
      const quickActions = el(
        "div",
        { className: "btn-group btn-group-sm" },
        el("a", { href: `#forecast?item=${encodeURIComponent(item.code)}`, className: "btn btn-outline-primary", title: "Dự báo 3 kịch bản" }, icon("bi-graph-up-arrow")),
        el("a", { href: `#orders?item=${encodeURIComponent(item.code)}`, className: "btn btn-outline-success", title: "Gợi ý nhập" }, icon("bi-cart-check")),
        el("a", { href: `#sensitivity?item=${encodeURIComponent(item.code)}`, className: "btn btn-outline-secondary", title: "Phân tích độ nhạy" }, icon("bi-sliders2-vertical"))
      );
      return [identity, grpBadge, format(item.available), format(item.prediction), budgetCell, statusCell, quickActions];
    });
    tableHost.replaceChildren(
      dataTable(headers, rows, {
        emptyMessage: "Không tìm thấy vật tư phù hợp. Hãy đổi từ khóa hoặc bỏ bộ lọc.",
        numericCols: [2, 3, 4],
      })
    );
  }
  searchInput.addEventListener("input", applyFilter);
  onlyAlertCheck.addEventListener("change", applyFilter);
  applyFilter();

  const excelBtn = downloadReportBtn("Excel NCKH (Bảng 15.1–15.7)", "bi-file-earmark-excel", "success", () =>
    apiDownloadPost(`${ds}/reports/excel`, ctx.getConfigs(), `bao_cao_nckh_${ds.slice(0, 8)}.xlsx`)
  );
  const pdfBtn = downloadReportBtn("Phiếu dự trù (PDF)", "bi-file-earmark-pdf", "outline-danger", () =>
    apiDownloadPost(`${ds}/reports/pdf`, ctx.getConfigs(), `phieu_de_xuat_${ds.slice(0, 8)}.pdf`)
  );

  const toolbar = el(
    "div",
    { className: "d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3" },
    el(
      "div",
      { className: "d-flex flex-wrap align-items-center gap-3" },
      searchInput,
      el("div", { className: "form-check mb-0" }, onlyAlertCheck, el("label", { className: "form-check-label small", for: "ov-only-alert" }, "Chỉ có cảnh báo"))
    ),
    el(
      "div",
      { className: "d-flex flex-wrap align-items-center gap-2" },
      countBadge,
      csvButton(
        csvHeaders,
        () => visible.map((i) => [i.code, i.name, i.demandGroup, i.available, i.pendingQty, i.prediction, i.suggestedC, i.budgetC, i.coverage, i.alerts, i.loss]),
        "tong_quan_kho.csv"
      ),
      excelBtn,
      pdfBtn,
      el("button", { type: "button", className: "btn btn-sm btn-outline-primary", onClick: () => ctx.refresh() }, icon("bi-arrow-clockwise"))
    )
  );

  const inventoryCard = card({
    title: "Danh mục tồn kho",
    body: el("div", {}, toolbar, tableHost),
    footer: "Tuần đủ dùng = tồn khả dụng ÷ dự báo tuần tới. Nhóm nhu cầu phân loại tự động theo ADI & CV² (Syntetos–Boylan).",
  });

  const priorityBody = priorities.length
    ? el(
        "div",
        {},
        priorities.slice(0, 6).map((item) => {
          const detail = item.risk
            ? `Tồn dư cơ sở ${format(item.risk)} đv (thấp: ${format(item.riskLow)})`
            : `${format(item.alerts)} lô cận/quá hạn`;
          return el(
            "a",
            {
              href: `#expiry?item=${encodeURIComponent(item.code)}`,
              className: "ms-priority-item",
            },
            el(
              "div",
              { className: "me-2 min-w-0" },
              el("div", { className: "fw-semibold small text-truncate" }, item.name),
              el("div", { className: "text-muted", style: "font-size:0.78rem" }, detail)
            ),
            el(
              "div",
              { className: "text-end text-nowrap" },
              item.loss > 0 ? el("div", { className: "fw-bold text-danger small" }, money(item.loss)) : null,
              el("span", { className: "text-primary small fw-semibold" }, "Chi tiết ", icon("bi-arrow-right"))
            )
          );
        })
      )
    : emptyState("Chưa có cảnh báo trong kỳ.", "bi-check-circle");

  const priorityCard = card({
    title: "Ưu tiên rà soát",
    subtitle: "Xếp theo giá trị tồn dư dự kiến (kịch bản cơ sở)",
    body: priorityBody,
  });

  const mainGrid = el(
    "div",
    { className: "row g-3" },
    el("div", { className: "col-12 col-xl-8" }, inventoryCard),
    el("div", { className: "col-12 col-xl-4" }, priorityCard)
  );

  const nodes = [heroBanner, kpiRow, chartsRow, statusCard, mainGrid].filter(Boolean);
  if (qualityTable && qualityTable.length) {
    nodes.push(
      card({
        className: "mt-3",
        title: "Bảng 15.2 · Kết quả kiểm tra chất lượng dữ liệu 5 bảng",
        subtitle: "Tổng hợp từ quy trình chuẩn hóa theo Phụ lục 2A",
        body: resultTable(qualityTable),
      })
    );
  }
  return nodes;
}

function openFefoModal(detail, lot) {
  const modalEl = document.getElementById("fefoModal");
  const titleEl = document.getElementById("fefoModalLabel");
  const bodyEl = document.getElementById("fefo-modal-body");
  if (!modalEl || !bodyEl) return;

  titleEl.replaceChildren(icon("bi-clock-history", "me-2"), `Lịch trình tiêu thụ FEFO · Lô ${lot.code}`);
  const schedule = detail.lotSchedule?.[lot.code] || [];
  const summary = el(
    "div",
    { className: "alert alert-light border small mb-3" },
    el("div", {}, el("strong", {}, `${detail.code} · ${detail.name}`), ` · Tồn đầu kỳ: `, el("strong", {}, `${format(lot.quantity)} đv`), ` · Hạn dùng: `, el("strong", {}, formatDate(lot.expiry)), ` (${lot.remaining} ngày)`),
    el("div", { className: "text-muted mt-1" }, lot.reason)
  );

  const tableEl = schedule.length
    ? dataTable(
        ["Tuần", "Tồn đầu tuần", "Xuất theo FEFO", "Hết hạn", "Tồn cuối tuần"],
        schedule.map((s) => [
          formatDate(s.week),
          format(s.start),
          format(s.issued),
          s.expired > 0 ? badge(format(s.expired), "danger") : "0",
          format(s.end),
        ]),
        { numericCols: [1, 2, 3, 4] }
      )
    : emptyState("Lô này không phát sinh tiêu thụ trong khoảng 26 tuần đầu.", "bi-calendar-x");

  bodyEl.replaceChildren(summary, tableEl);
  if (window.bootstrap?.Modal) window.bootstrap.Modal.getOrCreateInstance(modalEl).show();
}

export function renderStock(detail, expiryMode, ctx) {
  const statusVariant = {
    "Quá hạn": "danger",
    Cao: "danger",
    "Trung bình": "warning",
    Thấp: "success",
    "Chưa đủ cơ sở": "secondary",
  };
  const attention = detail.lots.filter((l) => l.quantity > 0 && ["Quá hạn", "Cao", "Trung bình"].includes(l.status));

  const canEditLots = !expiryMode && ctx?.hasPermission("datasets.manage");
  const headers = expiryMode
    ? ["Lô", "Tồn hiện tại", "Hạn dùng", "Ngày còn hạn", "Tồn dư (Thấp / Cơ sở / Cao)", "Giá trị tồn dư (₫)", "Mức cảnh báo", "Lý do cảnh báo", "FEFO"]
    : canEditLots
      ? ["Lô", "Số lượng", "Hạn dùng", "Đơn giá (₫)", "Ngày còn hạn", "Mức cảnh báo", "Thao tác"]
      : ["Lô", "Số lượng", "Hạn dùng", "Đơn giá (₫)", "Ngày còn hạn", "Mức cảnh báo"];
  const numericCols = expiryMode ? [1, 3, 5] : [1, 3, 4];

  let visible = detail.lots;
  const host = el("div");
  const count = el("span", { className: "badge text-bg-light border" });

  function show(onlyFlagged) {
    visible = onlyFlagged ? attention : detail.lots;
    count.textContent = `${visible.length}/${detail.lots.length} lô`;
    const rows = visible.map((lot) => {
      const trio =
        lot.risk != null ? `${format(lot.riskLow)} / ${format(lot.risk)} / ${format(lot.riskHigh)}` : "Chưa đủ cơ sở";
      if (expiryMode) {
        const fefoBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-sm btn-outline-primary text-nowrap",
            onClick: () => openFefoModal(detail, lot),
          },
          icon("bi-clock-history", "me-1"),
          "Lịch FEFO"
        );
        return [
          el("span", { className: "mono fw-semibold" }, lot.code),
          format(lot.quantity),
          formatDate(lot.expiry),
          format(lot.remaining),
          trio,
          lot.value != null ? format(lot.value) : "—",
          badge(lot.status, statusVariant[lot.status] || "secondary"),
          el("span", { className: "small text-muted" }, lot.reason || "—"),
          fefoBtn,
        ];
      }
      const baseRow = [
        el("span", { className: "mono fw-semibold" }, lot.code),
        format(lot.quantity),
        formatDate(lot.expiry),
        format(lot.cost),
        format(lot.remaining),
        badge(lot.status, statusVariant[lot.status] || "secondary"),
      ];
      if (canEditLots) {
        baseRow.push(
          lot.isCustom
            ? el(
                "button",
                {
                  type: "button",
                  className: "btn btn-sm btn-outline-danger",
                  onClick: async () => {
                    if (!window.confirm(`Xóa lô "${lot.code}" của vật tư ${detail.code}?`)) return;
                    try {
                      await apiDelete(`${ctx.getDataset()}/catalog/items/${encodeURIComponent(detail.code)}/lots/${encodeURIComponent(lot.code)}`);
                      toast(`Đã xóa lô ${lot.code}.`);
                      ctx.refresh();
                    } catch (err) {
                      toast(err.message, "danger");
                    }
                  },
                },
                icon("bi-trash", "me-1"),
                "Xóa lô"
              )
            : badge("Dữ liệu gốc", "light")
        );
      }
      return baseRow;
    });
    host.replaceChildren(
      dataTable(headers, rows, {
        emptyMessage: onlyFlagged ? "Không có lô ở mức cảnh báo Cao/Trung bình/Quá hạn." : "Vật tư này chưa có lô.",
        numericCols,
      })
    );
  }

  const actions = [];
  if (canEditLots && detail.isNew && detail.customItem) {
    actions.push(
      el(
        "button",
        {
          type: "button",
          className: "btn btn-sm btn-outline-primary",
          onClick: () => ctx.openEditItem(detail.customItem),
        },
        icon("bi-pencil", "me-1"),
        "Sửa vật tư"
      ),
      el(
        "button",
        {
          type: "button",
          className: "btn btn-sm btn-outline-danger",
          onClick: async () => {
            if (!window.confirm(`Xóa vĩnh viễn vật tư mới "${detail.code} · ${detail.name}" cùng các lô và giao dịch của nó?`)) return;
            try {
              await apiDelete(`${ctx.getDataset()}/catalog/items/${encodeURIComponent(detail.code)}`);
              toast(`Đã xóa vật tư ${detail.code}.`, "secondary");
              ctx.afterItemDeleted();
            } catch (err) {
              toast(err.message, "danger");
            }
          },
        },
        icon("bi-trash", "me-1"),
        "Xóa vật tư"
      )
    );
  }
  if (expiryMode) {
    const btnAll = el("button", { type: "button", className: "btn btn-sm btn-primary" }, "Tất cả");
    const btnFlag = el("button", { type: "button", className: "btn btn-sm btn-outline-primary" }, `Cần chú ý (${attention.length})`);
    btnAll.addEventListener("click", () => {
      btnAll.className = "btn btn-sm btn-primary";
      btnFlag.className = "btn btn-sm btn-outline-primary";
      show(false);
    });
    btnFlag.addEventListener("click", () => {
      btnAll.className = "btn btn-sm btn-outline-primary";
      btnFlag.className = "btn btn-sm btn-primary";
      show(true);
    });
    actions.push(el("div", { className: "btn-group btn-group-sm" }, btnAll, btnFlag));
  }
  actions.push(
    count,
    csvButton(
      headers,
      () =>
        visible.map((l) =>
          expiryMode
            ? [l.code, l.quantity, l.expiry, l.remaining, l.risk != null ? `${l.riskLow}/${l.risk}/${l.riskHigh}` : "Chưa đủ cơ sở", l.value, l.status, l.reason]
            : [l.code, l.quantity, l.expiry, l.cost, l.remaining, l.status]
        ),
      expiryMode ? "bang_15_5_canh_bao_lo.csv" : "danh_sach_lo.csv"
    )
  );
  show(false);

  const nodes = [
    card({
      title: expiryMode ? "Bảng 15.5 · Ước tính tồn dư theo lô tại hạn dùng (3 kịch bản)" : "Danh sách lô tồn kho",
      subtitle: `Kỳ kế hoạch bắt đầu ${formatDate(detail.dates[0])} · Tồn khả dụng ${format(detail.available)} đv · Nhóm nhu cầu: ${detail.profile?.demandGroup || "—"}`,
      actions,
      body: host,
      footer: expiryMode
        ? "Cao: tồn dư kịch bản cơ sở > 0 · Trung bình: chỉ tồn dư ở kịch bản thấp hoặc cận hạn ≤ 30 ngày · Chưa đủ cơ sở: hạn dùng > 26 tuần."
        : null,
    }),
  ];

  if (expiryMode && detail.explanation?.disclaimer) {
    nodes.push(
      el("div", { className: "alert alert-light border mt-3 small text-muted mb-0" }, icon("bi-info-circle", "me-2 text-primary"), detail.explanation.disclaimer)
    );
  }

  // Trên màn hình Vật tư & lô: cho phép nhập lô mới và ghi giao dịch xuất/nhập trực tiếp
  if (!expiryMode && ctx) {
    const canEdit = ctx.hasPermission("datasets.manage");
    const ds = ctx.getDataset();
    const todayIso = new Date().toISOString().slice(0, 10);
    const defaultExp = new Date(Date.now() + 180 * 86400000).toISOString().slice(0, 10);

    const lotForm = el(
      "form",
      { className: "row g-2 align-items-end" },
      el("div", { className: "col-sm-3" }, el("label", { className: "form-label small" }, "Số lô mới"), el("input", { className: "form-control form-control-sm mono", name: "lotCode", placeholder: `${detail.code}-L99`, required: true })),
      el("div", { className: "col-sm-2" }, el("label", { className: "form-label small" }, "Số lượng"), el("input", { className: "form-control form-control-sm", type: "number", name: "quantity", min: 1, value: detail.settings.pack || 10, required: true })),
      el("div", { className: "col-sm-3" }, el("label", { className: "form-label small" }, "Hạn dùng"), el("input", { className: "form-control form-control-sm", type: "date", name: "expiry", value: defaultExp, required: true })),
      el("div", { className: "col-sm-2" }, el("label", { className: "form-label small" }, "Đơn giá (₫)"), el("input", { className: "form-control form-control-sm", type: "number", name: "cost", min: 0, value: detail.settings.cost || 0, required: true })),
      el("div", { className: "col-sm-2" }, el("button", { type: "submit", className: "btn btn-sm btn-primary w-100", disabled: !canEdit }, icon("bi-plus-lg", "me-1"), "Nhập lô"))
    );
    lotForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = Object.fromEntries(new FormData(lotForm));
      try {
        await apiPost(`${ds}/catalog/items/${encodeURIComponent(detail.code)}/lots`, {
          lotCode: fd.lotCode,
          quantity: Number(fd.quantity),
          expiry: fd.expiry,
          cost: Number(fd.cost),
        });
        toast(`Đã nhập lô ${fd.lotCode} cho ${detail.code}.`);
        ctx.refresh();
      } catch (err) {
        toast(err.message, "danger");
      }
    });

    const lotOptions = [
      el("option", { value: "AUTO" }, "Tự động trừ theo FEFO"),
      ...detail.lots.map((l) => el("option", { value: l.code }, `${l.code} (tồn ${l.quantity})`)),
    ];
    const txForm = el(
      "form",
      { className: "row g-2 align-items-end" },
      el(
        "div",
        { className: "col-sm-3" },
        el("label", { className: "form-label small" }, "Loại giao dịch"),
        el(
          "select",
          { className: "form-select form-select-sm", name: "txType" },
          el("option", { value: "xuất sử dụng" }, "Xuất sử dụng (tính nhu cầu)"),
          el("option", { value: "nhập" }, "Nhập bổ sung vào lô"),
          el("option", { value: "điều chuyển" }, "Điều chuyển kho"),
          el("option", { value: "hoàn trả" }, "Hoàn trả về kho"),
          el("option", { value: "hủy" }, "Hủy lô hết hạn")
        )
      ),
      el("div", { className: "col-sm-3" }, el("label", { className: "form-label small" }, "Số lô"), el("select", { className: "form-select form-select-sm", name: "lotCode" }, ...lotOptions)),
      el("div", { className: "col-sm-2" }, el("label", { className: "form-label small" }, "Số lượng"), el("input", { className: "form-control form-control-sm", type: "number", name: "quantity", min: 1, value: 10, required: true })),
      el("div", { className: "col-sm-2" }, el("label", { className: "form-label small" }, "Ngày"), el("input", { className: "form-control form-control-sm", type: "date", name: "txDate", value: todayIso, required: true })),
      el("div", { className: "col-sm-2" }, el("button", { type: "submit", className: "btn btn-sm btn-success w-100", disabled: !canEdit }, icon("bi-arrow-left-right", "me-1"), "Ghi nhận"))
    );
    txForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = Object.fromEntries(new FormData(txForm));
      try {
        await apiPost(`${ds}/catalog/items/${encodeURIComponent(detail.code)}/transactions`, {
          txType: fd.txType,
          lotCode: fd.lotCode,
          quantity: Number(fd.quantity),
          txDate: fd.txDate,
          note: "",
        });
        toast(`Đã ghi giao dịch ${fd.txType} (${fd.quantity} đv).`);
        ctx.refresh();
      } catch (err) {
        toast(err.message, "danger");
      }
    });

    nodes.push(
      el(
        "div",
        { className: "row g-3 mt-1" },
        el(
          "div",
          { className: "col-12" },
          card({
            title: "Nhập lô mới vào kho",
            subtitle: canEdit ? "Tự động cập nhật tồn khả dụng và dự báo FEFO" : "Đăng nhập Thủ kho / Quản trị để nhập lô",
            body: lotForm,
          })
        ),
        el(
          "div",
          { className: "col-12" },
          card({
            title: "Ghi nhận giao dịch xuất / nhập trực tiếp",
            subtitle: "Giao dịch 'Xuất sử dụng' sẽ tự động cập nhật chuỗi nhu cầu tuần (phục vụ tích lũy dữ liệu cho vật tư mới)",
            body: txForm,
          })
        )
      )
    );

    if (detail.transactions?.length) {
      nodes.push(
        card({
          className: "mt-3",
          title: "Giao dịch trực tiếp gần đây",
          body: dataTable(
            ["Ngày", "Loại", "Số lô", "Số lượng", "Người ghi", "Thời điểm"],
            detail.transactions.map((t) => [
              formatDate(t.tx_date),
              badge(t.tx_type, t.tx_type === "nhập" ? "success" : t.tx_type === "xuất sử dụng" ? "primary" : "secondary"),
              el("span", { className: "mono" }, t.lot_code),
              format(t.quantity),
              t.username || "—",
              formatDateTime(t.created_utc),
            ]),
            { numericCols: [3] }
          ),
        })
      );
    }
  }
  return nodes;
}

export function renderForecast(detail, ctx) {
  const past = detail.weeks.map((date, i) => ({ date, value: detail.demand[i], forecast: false }));
  const future = detail.dates.map((date, i) => ({
    date,
    value: detail.predictions[i],
    low: detail.predictionsLow?.[i],
    high: detail.predictionsHigh?.[i],
    forecast: true,
  }));
  const points = [...past.slice(-26), ...future.slice(0, 12)];
  const { chart, disconnect } = createForecastChart(points, format, formatDate);
  ctx.setDispose(disconnect);

  const headers = ["Tuần", "Thực tế", "Dự báo (Cơ sở)", "Kịch bản thấp", "Kịch bản cao"];
  const allRows = [...past, ...future].map(({ date, value, forecast, low, high }) => [
    date,
    forecast ? null : value,
    forecast ? value : null,
    forecast ? low : null,
    forecast ? high : null,
  ]);
  const displayed = points.map(({ date, value, forecast, low, high }) => [
    formatDate(date),
    forecast ? null : format(value),
    forecast ? format(value) : null,
    forecast ? format(low) : null,
    forecast ? format(high) : null,
  ]);

  const legend = el(
    "div",
    { className: "d-flex flex-wrap align-items-center gap-3 small" },
    el("span", {}, el("span", { className: "lm-legend-dot", style: `background:${actualColor}` }), "Thực tế"),
    el("span", {}, el("span", { className: "lm-legend-dot", style: `background:${forecastColor}` }), "Dự báo cơ sở"),
    el("span", {}, el("span", { className: "lm-legend-dot border", style: `background:${bandFill}` }), "Dải Thấp – Cao (phân vị sai số)")
  );

  const q = detail.residualQuantiles;
  const note = q
    ? `Dải kịch bản Thấp/Cao tính từ phân vị 10% (${format(q.q10)}) và 90% (${format(q.q90)}) của sai số lịch sử — không phải khoảng xác suất đã hiệu chỉnh.`
    : "";

  const modeAlert =
    detail.forecastMode && detail.forecastMode !== "random-forest"
      ? el(
          "div",
          { className: "alert alert-warning d-flex align-items-center gap-2 small mb-3" },
          icon("bi-stars", "fs-5"),
          el(
            "div",
            {},
            el("strong", {}, detail.forecastModeLabel),
            " — Hệ thống tự động giữ ổn định dự báo FEFO và sẽ chuyển sang Random Forest khi vật tư tích lũy đủ 52 tuần dữ liệu (đúng Mục 14.3 Đề cương)."
          )
        )
      : null;

  return [
    modeAlert,
    card({
      className: "mb-3",
      title: "Hình 2 · Biểu đồ nhu cầu thực tế và dự báo 3 kịch bản theo tuần",
      subtitle: `${detail.forecastModeLabel || "Random Forest"} · 26 tuần gần nhất và 12 tuần dự báo`,
      actions: legend,
      body: chart,
      footer: note,
    }),
    card({
      title: "Bảng số liệu dự báo 3 kịch bản",
      subtitle: "Tệp CSV xuất bao gồm toàn bộ lịch sử và toàn bộ kỳ dự báo",
      actions: csvButton(headers, allRows, "du_bao_3_kich_ban.csv"),
      body: dataTable(headers, displayed, { numericCols: [1, 2, 3, 4] }),
    }),
  ].filter(Boolean);
}

export async function renderOrders(detail, endpoint, ctx) {
  const historyHost = el("div");
  const headers = ["Tuần kế hoạch", "Đề xuất", "Sau rà soát", "Người duyệt", "Ghi chú", "Lưu lúc"];

  async function loadHistory() {
    const rows = await apiGet(endpoint("/reviews"));
    const tableRows = rows.map((r) => [
      formatDate(r.planningWeek),
      format(r.suggested),
      format(r.approved),
      r.reviewer || "—",
      r.note || "—",
      formatDateTime(r.createdAt),
    ]);
    historyHost.replaceChildren(
      card({
        title: "Lịch sử rà soát quyết định nhập hàng",
        actions: rows.length
          ? csvButton(
              headers,
              rows.map((r) => [r.planningWeek, r.suggested, r.approved, r.reviewer, r.note, r.createdAt]),
              "lich_su_ra_soat.csv"
            )
          : null,
        body: dataTable(headers, tableRows, { emptyMessage: "Chưa có quyết định cho vật tư này.", numericCols: [1, 2] }),
      })
    );
  }
  await loadHistory();

  const policies = [
    ["A", "Phương án A · Trung bình lịch sử", "bg-secondary-subtle text-secondary"],
    ["B", "Phương án B · Random Forest", "bg-info-subtle text-info"],
    ["C", "Phương án C · Xét hạn dùng (Khuyến nghị)", "bg-primary-subtle text-primary"],
  ];
  const policyRow = el(
    "div",
    { className: "row g-3 mb-3" },
    policies.map(([key, label, tone]) =>
      el(
        "div",
        { className: "col-md-4" },
        statTile({
          label,
          value: `${format(detail.suggestions[key])} đv`,
          iconName: key === "C" ? "bi-stars" : "bi-calculator",
          iconBg: tone,
        })
      )
    )
  );

  // Khung giải thích quyết định minh bạch (Mục 14.9 & 14.12)
  const exp = detail.explanation;
  const ds = ctx.getDataset();
  const explainCard = card({
    className: "mb-3 border-primary-subtle",
    title: "Giải thích căn cứ gợi ý nhập hàng",
    actions: downloadReportBtn("Xuất Phiếu đề xuất (PDF)", "bi-file-earmark-pdf", "outline-danger", () =>
      apiDownloadPost(`${ds}/reports/pdf`, ctx.getConfigs(), `phieu_de_xuat_${ds.slice(0, 8)}.pdf`)
    ),
    body: el(
      "div",
      {},
      el("p", { className: "mb-2 small" }, exp.summary),
      el(
        "div",
        { className: "row g-2 small text-muted mb-2" },
        el("div", { className: "col-6 col-md-2" }, "Nhu cầu bảo vệ: ", el("strong", { className: "text-dark" }, format(exp.protectionDemand))),
        el("div", { className: "col-6 col-md-2" }, "Tồn khả dụng: ", el("strong", { className: "text-dark" }, format(exp.available))),
        el("div", { className: "col-6 col-md-2" }, "Hàng chờ về: ", el("strong", { className: "text-primary" }, format(exp.pendingInbound))),
        el("div", { className: "col-6 col-md-2" }, "Tồn dự phòng: ", el("strong", { className: "text-dark" }, format(exp.reserve))),
        el("div", { className: "col-6 col-md-2" }, "Quy cách / MOQ: ", el("strong", { className: "text-dark" }, `${exp.pack} / ${exp.moq || "—"}`)),
        el("div", { className: "col-6 col-md-2" }, "Mục tiêu đáp ứng: ", el("strong", { className: "text-success" }, `${exp.targetFillRate}%`))
      ),
      el("div", { className: "small text-muted fst-italic" }, icon("bi-shield-check", "me-1 text-primary"), exp.disclaimer)
    ),
  });

  const canApprove = ctx.hasPermission("orders.approve");
  let reviewBody;
  if (!canApprove) {
    reviewBody = el(
      "div",
      { className: "alert alert-info d-flex flex-wrap align-items-center justify-content-between gap-2 mb-0" },
      el("span", {}, icon("bi-lock", "me-2"), "Vui lòng đăng nhập tài khoản Thủ kho / Quản trị để lưu quyết định nhập hàng."),
      el(
        "button",
        { type: "button", className: "btn btn-sm btn-primary", onClick: () => ctx.openLogin() },
        icon("bi-box-arrow-in-right", "me-1"),
        "Đăng nhập"
      )
    );
  } else {
    const approvedInput = el("input", {
      type: "number",
      className: "form-control",
      name: "approved",
      value: detail.suggestions.C,
      min: 0,
      step: detail.settings.pack,
      required: true,
    });
    const noteInput = el("textarea", { className: "form-control", name: "note", rows: 2, maxlength: 1000 });
    const feedback = el("div", { className: "small" });
    const submitBtn = el("button", { type: "submit", className: "btn btn-primary" }, icon("bi-check2-circle", "me-1"), "Lưu quyết định");
    const form = el(
      "form",
      {},
      el(
        "div",
        { className: "row g-3 mb-3" },
        el("div", { className: "col-md-4" }, el("label", { className: "form-label" }, `Lượng nhập sau rà soát (bội số ${detail.settings.pack})`), approvedInput),
        el("div", { className: "col-md-8" }, el("label", { className: "form-label" }, "Ghi chú (bắt buộc nếu điều chỉnh khác đề xuất)"), noteInput)
      ),
      el("div", { className: "d-flex align-items-center gap-3" }, submitBtn, feedback)
    );
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const approved = Number(approvedInput.value);
      const note = noteInput.value.trim();
      if (approved !== detail.suggestions.C && !note) {
        feedback.className = "small text-danger";
        feedback.textContent = "Nhập lý do khi điều chỉnh lượng đề xuất.";
        return;
      }
      submitBtn.disabled = true;
      feedback.textContent = "";
      try {
        await apiPost(endpoint("/reviews"), { settings: detail.settings, approved, note });
        toast("Đã lưu quyết định nhập hàng.");
        noteInput.value = "";
        await loadHistory();
      } catch (err) {
        feedback.className = "small text-danger";
        feedback.textContent = err.message;
      } finally {
        submitBtn.disabled = false;
      }
    });
    reviewBody = form;
  }

  return [
    policyRow,
    explainCard,
    card({
      className: "mb-3",
      title: "Rà soát & phê duyệt phương án C",
      body: reviewBody,
    }),
    historyHost,
  ];
}

function renderImportanceBars(items) {
  if (!items || !items.length) return emptyState("Chưa đủ tuần kiểm tra để tính Permutation Importance.");
  const maxImp = Math.max(0.01, ...items.map((x) => Math.abs(x.importance)));
  return el(
    "div",
    { className: "d-flex flex-column gap-2" },
    items.slice(0, 10).map((item) => {
      const pct = Math.min(100, Math.max(2, (Math.max(0, item.importance) / maxImp) * 100));
      return el(
        "div",
        { className: "row align-items-center g-2 small" },
        el("div", { className: "col-sm-4 text-truncate fw-medium", title: item.feature }, item.feature),
        el(
          "div",
          { className: "col-sm-6" },
          el(
            "div",
            { className: "progress", style: "height: 0.65rem" },
            el("div", {
              className: `progress-bar ${item.importance >= 0 ? "bg-primary" : "bg-secondary"}`,
              style: `width: ${pct}%`,
            })
          )
        ),
        el("div", { className: "col-sm-2 text-end mono text-muted" }, `${format(item.importance)} ± ${format(item.std)}`)
      );
    })
  );
}

export function renderAnalysis(view, detail, endpoint, ctx) {
  const isSim = view === "simulation";
  const output = el("div", { className: "mt-3" });
  const periodsInput = el("input", { type: "number", className: "form-control", name: "periods", value: 13, min: 13, max: 26, required: true });
  const openingInput = isSim
    ? el("input", { type: "number", className: "form-control", name: "opening", value: 100, min: 0, max: 1000000, required: true })
    : null;
  const tuneCheck = !isSim
    ? el("input", { type: "checkbox", className: "form-check-input", id: "eval-tune" })
    : null;
  const feedback = el("span", { className: "small text-muted" });
  const submitBtn = el("button", { type: "submit", className: "btn btn-primary" }, icon("bi-play-fill", "me-1"), isSim ? "Chạy mô phỏng" : "Chạy kiểm định");

  const form = el(
    "form",
    {},
    el(
      "div",
      { className: "row g-3 align-items-end" },
      el("div", { className: "col-sm-4 col-md-3" }, el("label", { className: "form-label" }, "Số tuần kiểm tra (13–26)"), periodsInput),
      isSim
        ? el("div", { className: "col-sm-4 col-md-3" }, el("label", { className: "form-label" }, "Tồn đầu mô phỏng"), openingInput)
        : el(
            "div",
            { className: "col-sm-6 col-md-5" },
            el("div", { className: "form-check mb-2" }, tuneCheck, el("label", { className: "form-check-label small", for: "eval-tune" }, "Chọn siêu tham số cuốn chiếu trong tập huấn luyện (36 tổ hợp, Mục 14.9 — mất ~10–20 giây)"))
          ),
      el("div", { className: "col-auto d-flex align-items-center gap-3" }, submitBtn, feedback)
    )
  );

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    submitBtn.disabled = true;
    feedback.className = "small text-muted";
    feedback.textContent = tuneCheck?.checked ? "Đang tìm siêu tham số cuốn chiếu và kiểm định…" : "Đang tính toán…";
    output.replaceChildren();
    const periods = Number(periodsInput.value);
    const input = { kind: view, dataset: ctx.getDataset(), code: ctx.getSelected(), periods };
    if (isSim) {
      input.opening = Number(openingInput.value);
      input.settings = detail.settings;
    } else {
      input.tune = Boolean(tuneCheck?.checked);
    }
    try {
      const reportRecord = await apiPost("research/runs", input);
      const result = reportRecord.result;
      feedback.className = "small text-success";
      feedback.textContent = `Đã lưu hồ sơ nghiên cứu (${reportRecord.id.slice(0, 12)}).`;

      const rows = isSim ? result.summary || result : result.metrics;
      const headers = Object.keys(rows[0]);
      const actions = el(
        "div",
        { className: "d-flex flex-wrap gap-2 mb-3" },
        csvButton(headers, rows.map((r) => headers.map((k) => r[k])), isSim ? "bang_15_6_mo_phong.csv" : "bang_15_3_kiem_dinh.csv"),
        el(
          "a",
          {
            className: "btn btn-sm btn-outline-primary",
            href: `/api/v1/research/runs/${reportRecord.id}`,
            download: `ho-so-${reportRecord.id.slice(0, 12)}.json`,
          },
          icon("bi-filetype-json", "me-1"),
          "Tải hồ sơ JSON tái lập"
        )
      );

      output.append(actions);
      const s = reportRecord.specification;
      output.append(
        el("p", { className: "small text-muted" }, `Hồ sơ ${reportRecord.id.slice(0, 12)} · phương pháp ${s.engine.methodVersion} · kỳ kiểm tra ${formatDate(s.firstTestWeek)} – ${formatDate(s.lastTestWeek)}`)
      );
      output.append(el("h3", { className: "h6" }, isSim ? "Bảng 15.6 · So sánh ba phương án nhập hàng" : "Bảng 15.3 · Độ chính xác dự báo ngoài mẫu"), resultTable(rows));

      if (!isSim) {
        const profile = result.trainingProfile;
        output.append(
          el(
            "div",
            { className: "alert alert-light border mt-3 mb-3 small" },
            el("div", {}, `Chênh lệch MAE (Random Forest − ${result.baseline}): `, el("strong", {}, format(result.difference)), `. KTC 95% bootstrap khối 4 tuần: ${format(result.low)} đến ${format(result.high)}.`),
            result.scenarioCoverage != null
              ? el("div", { className: "mt-1" }, "Tỷ lệ nhu cầu thực tế nằm trong dải kịch bản Thấp – Cao: ", el("strong", {}, `${format(result.scenarioCoverage)}%`))
              : null,
            profile
              ? el(
                  "div",
                  { className: "text-muted mt-1" },
                  `Phân loại nhu cầu (Syntetos–Boylan): `,
                  el("strong", { className: "text-dark" }, profile.demandGroup),
                  ` · ADI = ${format(profile.averageDemandInterval)} · CV² = ${format(profile.positiveDemandCvSquared)} · ${profile.zeroWeeks}/${profile.weeks} tuần bằng 0.`
                )
              : null,
            result.tuning
              ? el("div", { className: "text-muted mt-1 mono" }, `Siêu tham số chọn (${result.tuning.candidates} tổ hợp, MAE val ${result.tuning.validationMae}): ${JSON.stringify(result.tuning.bestParams)}`)
              : null
          )
        );
        if (result.subgroups?.length) {
          output.append(
            el("h3", { className: "h6 mt-3" }, "Bảng 15.4 · Hiệu năng theo giai đoạn (Tuần thường vs Tuần lễ, Tết)"),
            resultTable(result.subgroups)
          );
        }
        if (result.permutationImportance?.length) {
          output.append(
            card({
              className: "mt-3",
              title: "Mức quan trọng biến theo hoán vị (Permutation Importance · Mục 14.10)",
              subtitle: "Mức tăng MAE khi hoán vị từng biến trên kỳ kiểm tra — chỉ mô tả hành vi mô hình, không suy diễn nhân quả",
              body: renderImportanceBars(result.permutationImportance),
            })
          );
        }
        output.append(el("h3", { className: "h6 mt-3" }, "Chi tiết dự báo từng tuần ngoài mẫu"), resultTable(result.rows));
      } else if (result.weekly) {
        const eligible = result.policiesMeetingTarget.join(", ") || "không có";
        const wHeaders = Object.keys(result.weekly[0]);
        output.append(
          el("div", { className: "alert alert-light border mt-3 small" }, `Phương án đạt mức đáp ứng ${format(result.targetFillRate)}%: ${eligible}. Mô phỏng dùng tồn đầu kỳ giả lập và cấp phát FEFO.`),
          el(
            "div",
            { className: "d-flex align-items-center justify-content-between mt-3 mb-2" },
            el("h3", { className: "h6 mb-0" }, "Nhật ký mô phỏng theo tuần"),
            csvButton(wHeaders, result.weekly.map((r) => wHeaders.map((k) => r[k])), "nhat_ky_mo_phong.csv", "Xuất nhật ký tuần CSV")
          ),
          resultTable(result.weekly)
        );
      }
    } catch (err) {
      feedback.className = "small text-danger";
      feedback.textContent = err.message;
    } finally {
      submitBtn.disabled = false;
    }
  });

  return [
    card({
      title: isSim ? "Điều kiện mô phỏng A/B/C" : "Kiểm định cuốn chiếu & giải thích mô hình",
      body: el("div", {}, form, output),
    }),
  ];
}

export function renderSensitivity(detail, endpoint, ctx) {
  const output = el("div", { className: "mt-3" });
  const periodsInput = el("input", { type: "number", className: "form-control", value: 13, min: 13, max: 26, required: true });
  const openingInput = el("input", { type: "number", className: "form-control", value: 100, min: 0, max: 1000000, required: true });
  const feedback = el("span", { className: "small text-muted" });
  const submitBtn = el("button", { type: "submit", className: "btn btn-primary" }, icon("bi-sliders2-vertical", "me-1"), "Chạy phân tích độ nhạy");

  const form = el(
    "form",
    {},
    el(
      "div",
      { className: "row g-3 align-items-end" },
      el("div", { className: "col-sm-4 col-md-3" }, el("label", { className: "form-label" }, "Số tuần (13–26)"), periodsInput),
      el("div", { className: "col-sm-4 col-md-3" }, el("label", { className: "form-label" }, "Tồn đầu mô phỏng"), openingInput),
      el("div", { className: "col-auto d-flex align-items-center gap-3" }, submitBtn, feedback)
    )
  );

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    submitBtn.disabled = true;
    feedback.className = "small text-muted";
    feedback.textContent = "Đang quét lưới độ nhạy…";
    output.replaceChildren();
    try {
      const data = await apiPost(endpoint("/sensitivity"), {
        settings: detail.settings,
        periods: Number(periodsInput.value),
        opening: Number(openingInput.value),
      });
      feedback.className = "small text-success";
      feedback.textContent = "Hoàn tất phân tích độ nhạy.";

      const { chart, disconnect } = createSensitivityChart(data.reserveSweep);
      ctx.setDispose(disconnect);

      const legend = el(
        "div",
        { className: "d-flex flex-wrap gap-3 small" },
        el("span", {}, el("span", { className: "lm-legend-dot", style: "background:#6c757d" }), "Phương án A"),
        el("span", {}, el("span", { className: "lm-legend-dot", style: "background:#0d6efd" }), "Phương án B"),
        el("span", {}, el("span", { className: "lm-legend-dot", style: "background:#198754" }), "Phương án C")
      );

      const resRows = data.reserveSweep.map((r) => ({
        "Mức dự phòng": r.reserve,
        "Hết hạn PA A (₫)": r.costA,
        "Hết hạn PA B (₫)": r.costB,
        "Hết hạn PA C (₫)": r.costC,
        "Đáp ứng PA C (%)": r.fillC,
      }));
      const leadRows = data.leadSweep.map((r) => ({
        "Thời gian giao (tuần)": r.lead,
        "Hết hạn PA A (₫)": r.costA,
        "Hết hạn PA B (₫)": r.costB,
        "Hết hạn PA C (₫)": r.costC,
        "Đáp ứng PA C (%)": r.fillC,
      }));
      const shelfRows = data.shelfSweep.map((r) => ({
        "Hạn dùng lô mới (tuần)": r.shelf,
        "Hết hạn PA A (₫)": r.costA,
        "Hết hạn PA B (₫)": r.costB,
        "Hết hạn PA C (₫)": r.costC,
        "Đáp ứng PA C (%)": r.fillC,
      }));

      output.append(
        card({
          className: "mb-3",
          title: "Hình 3 · Phân tích độ nhạy giá trị hết hạn theo mức dự phòng",
          actions: legend,
          body: chart,
        }),
        el(
          "div",
          { className: "row g-3" },
          el("div", { className: "col-12" }, card({ title: "1. Độ nhạy theo mức tồn dự phòng", body: resultTable(resRows) })),
          el("div", { className: "col-lg-6" }, card({ title: "2. Độ nhạy theo thời gian giao hàng", body: resultTable(leadRows) })),
          el("div", { className: "col-lg-6" }, card({ title: "3. Độ nhạy theo hạn dùng lô mới", body: resultTable(shelfRows) }))
        )
      );
    } catch (err) {
      feedback.className = "small text-danger";
      feedback.textContent = err.message;
    } finally {
      submitBtn.disabled = false;
    }
  });

  return [
    card({
      title: "Phân tích độ nhạy mô phỏng (Mục 14.10 · Hình 3)",
      subtitle: "Đánh giá tính ổn định của phương án A/B/C khi thay đổi tồn dự phòng, thời gian giao hàng và hạn dùng lô mới",
      body: el("div", {}, form, output),
    }),
  ];
}

export function renderSettings(settings, code, ctx, detail) {
  const defs = [
    ["lead", "Thời gian giao (tuần)", 1, 8, 1],
    ["pack", "Quy cách đóng gói", 1, 10000, 1],
    ["reserve", "Tồn dự phòng", 0, 100000, 1],
    ["shelf", "Hạn dùng lô mới (tuần)", 2, 52, 1],
    ["target", "Mức đáp ứng mục tiêu", 0.7, 1, 0.01],
    ["cost", "Đơn giá lô mới (₫)", 0, 1000000000, 1],
    ["moq", "Lượng đặt tối thiểu (MOQ)", 0, 1000000, 1],
  ];

  let pendingList = (settings.pending || []).map((p) => ({ ...p }));
  const pendingHost = el("div");

  function drawPending() {
    if (!pendingList.length) {
      pendingHost.replaceChildren(el("p", { className: "small text-muted mb-2" }, "Chưa có đơn hàng chờ về."));
      return;
    }
    pendingHost.replaceChildren(
      ...pendingList.map((p, idx) =>
        el(
          "div",
          { className: "row g-2 align-items-center mb-2" },
          el(
            "div",
            { className: "col-5 col-sm-4" },
            el("div", { className: "input-group input-group-sm" },
              el("span", { className: "input-group-text" }, "Về sau (tuần)"),
              el("input", {
                type: "number",
                className: "form-control",
                min: 1,
                max: 52,
                value: p.weeksAway,
                onInput: (e) => { pendingList[idx].weeksAway = Math.max(1, Number(e.target.value) || 1); },
              })
            )
          ),
          el(
            "div",
            { className: "col-5 col-sm-4" },
            el("div", { className: "input-group input-group-sm" },
              el("span", { className: "input-group-text" }, "Số lượng"),
              el("input", {
                type: "number",
                className: "form-control",
                min: 1,
                max: 1000000,
                value: p.quantity,
                onInput: (e) => { pendingList[idx].quantity = Math.max(1, Number(e.target.value) || 1); },
              })
            )
          ),
          el(
            "div",
            { className: "col-2" },
            el("button", {
              type: "button",
              className: "btn btn-sm btn-outline-danger",
              onClick: () => {
                pendingList.splice(idx, 1);
                drawPending();
              },
            }, icon("bi-trash"))
          )
        )
      )
    );
  }
  drawPending();

  const addPendingBtn = el(
    "button",
    {
      type: "button",
      className: "btn btn-sm btn-outline-primary mb-3",
      onClick: () => {
        pendingList.push({ weeksAway: 1, quantity: settings.pack || 10 });
        drawPending();
      },
    },
    icon("bi-plus-lg", "me-1"),
    "Thêm đơn hàng chờ về"
  );

  const canPersist = ctx.hasPermission("datasets.manage");
  const submitBtn = el(
    "button",
    { type: "submit", className: "btn btn-primary" },
    icon("bi-check2", "me-1"),
    canPersist ? "Lưu cố định vào CSDL" : "Áp dụng trong phiên"
  );

  const form = el(
    "form",
    {},
    el(
      "div",
      { className: "row g-3 mb-3" },
      defs.map(([key, label, min, max, step]) =>
        el(
          "div",
          { className: "col-sm-6 col-lg-4" },
          el("label", { className: "form-label" }, label),
          el("input", { type: "number", className: "form-control", name: key, value: settings[key] ?? 0, min, max, step, required: true })
        )
      )
    ),
    el("hr", {}),
    el("h3", { className: "h6 mb-2" }, "Hàng đang chờ về (Pending Orders)"),
    pendingHost,
    addPendingBtn,
    el("div", {}, submitBtn)
  );

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const values = Object.fromEntries(Array.from(new FormData(form), ([k, v]) => [k, Number(v)]));
    values.pending = pendingList.filter((p) => p.quantity > 0);
    if (canPersist) {
      submitBtn.disabled = true;
      try {
        await apiPut(`${ctx.getDataset()}/items/${encodeURIComponent(code)}/settings`, values);
        ctx.updateConfig(code, values);
        toast(`Đã lưu cố định cấu hình cho ${code} vào cơ sở dữ liệu.`);
      } catch (err) {
        toast(err.message, "danger");
      } finally {
        submitBtn.disabled = false;
      }
    } else {
      ctx.updateConfig(code, values);
      toast(`Đã áp dụng tạm trong phiên cho ${code} (đăng nhập để lưu cố định).`, "info");
    }
  });

  return [
    card({
      title: `Tham số đặt hàng & hàng chờ về · ${code}`,
      subtitle: canPersist
        ? "Các thay đổi được lưu cố định trong cơ sở dữ liệu (giữ nguyên sau khi tải lại trang)"
        : "Đang ở chế độ chỉ xem — đăng nhập Thủ kho / Quản trị để lưu cố định",
      actions: detail?.settingsPersisted ? badge("Đã lưu trong CSDL", "success") : null,
      body: form,
    }),
  ];
}

export function renderInput(ctx) {
  const canUpload = ctx.hasPermission("datasets.manage");
  const lockAlert = !canUpload
    ? el(
        "div",
        { className: "alert alert-info d-flex align-items-center justify-content-between py-2 small mb-3" },
        el("span", {}, icon("bi-lock", "me-1"), "Đăng nhập tài khoản Thủ kho / Quản trị để nạp bộ dữ liệu mới."),
        el("button", { type: "button", className: "btn btn-sm btn-primary", onClick: () => ctx.openLogin() }, "Đăng nhập")
      )
    : null;

  // 1. Card nạp Excel 5 bảng chuẩn hóa (Phụ lục 2A + Bảng 15.2)
  const excelNameInput = el("input", { type: "text", className: "form-control", placeholder: "VD: Kho Khoa Dược · Quý 1/2027", maxlength: 100 });
  const excelInput = el("input", { type: "file", accept: ".xlsx", className: "form-control", required: true });
  const excelFeedback = el("div", { className: "small mt-2" });
  const excelQualityHost = el("div", { className: "mt-3" });
  const excelBtn = el("button", { type: "submit", className: "btn btn-success", disabled: !canUpload }, icon("bi-file-earmark-spreadsheet", "me-1"), "Chuẩn hóa & Nạp Excel 5 bảng");

  const excelForm = el(
    "form",
    {},
    el(
      "div",
      { className: "row g-3 align-items-end" },
      el("div", { className: "col-md-4" }, el("label", { className: "form-label" }, "Tên bộ dữ liệu / Kỳ kho"), excelNameInput),
      el("div", { className: "col-md-5" }, el("label", { className: "form-label" }, "Tệp Excel 5 bảng (", el("code", {}, "DanhMucVatTu, Lo, GiaoDich..."), ")"), excelInput),
      el("div", { className: "col-auto d-flex flex-wrap gap-2" },
        excelBtn,
        el("a", { className: "btn btn-outline-secondary", href: "/api/v1/datasets/template-5-tables.xlsx", download: "mau_5_bang_phu_luc_2A.xlsx" }, icon("bi-download", "me-1"), "Tệp mẫu (.xlsx)")
      )
    ),
    excelFeedback,
    excelQualityHost
  );

  excelForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const file = excelInput.files[0];
    if (!file) return;
    excelBtn.disabled = true;
    excelFeedback.className = "small text-muted mt-2";
    excelFeedback.textContent = "Đang chuẩn hóa 5 bảng và kiểm tra cân bằng xuất–nhập–tồn…";
    excelQualityHost.replaceChildren();
    try {
      const dsName = excelNameInput.value.trim();
      const qs = dsName ? `?name=${encodeURIComponent(dsName)}` : "";
      const result = await apiUploadBinary(`datasets/upload-excel${qs}`, file);
      excelFeedback.className = "small text-success mt-2";
      excelFeedback.textContent = `Nạp thành công "${result.name || result.id.slice(0, 8)}" (${result.items} mã · ${result.weeks} tuần).`;
      toast("Đã chuẩn hóa và lưu bộ dữ liệu kho mới.");
      if (result.metadata?.qualityTable) {
        const openBtn = el(
          "button",
          { type: "button", className: "btn btn-sm btn-primary mb-2", onClick: () => ctx.switchDataset(result.id, result.name) },
          icon("bi-arrow-right-circle", "me-1"),
          "Mở bộ dữ liệu này ngay"
        );
        excelQualityHost.append(
          openBtn,
          el("h3", { className: "h6" }, "Bảng 15.2 · Kết quả kiểm tra chất lượng dữ liệu"),
          resultTable(result.metadata.qualityTable)
        );
        if (result.metadata.discrepancies?.length) {
          excelQualityHost.append(
            el("h4", { className: "h6 mt-3 text-warning" }, `Nhật ký sai lệch cần truy vết (${result.metadata.discrepancies.length})`),
            resultTable(result.metadata.discrepancies.slice(0, 20))
          );
        }
      }
    } catch (err) {
      excelFeedback.className = "small text-danger mt-2";
      excelFeedback.textContent = err.message;
    } finally {
      excelBtn.disabled = false;
    }
  });

  // 2. Card nạp 2 tệp CSV tổng hợp
  const demandInput = el("input", { type: "file", name: "demand", accept: ".csv", className: "form-control", required: true });
  const lotsInput = el("input", { type: "file", name: "lots", accept: ".csv", className: "form-control", required: true });
  const feedback = el("span", { className: "small" });
  const submitBtn = el("button", { type: "submit", className: "btn btn-primary", disabled: !canUpload }, icon("bi-cloud-arrow-up", "me-1"), "Nạp 2 tệp CSV");

  const uploadForm = el(
    "form",
    {},
    el(
      "div",
      { className: "row g-3 mb-3" },
      el("div", { className: "col-md-6" }, el("label", { className: "form-label" }, "Nhu cầu theo tuần ", el("code", {}, "week,item,demand")), demandInput),
      el("div", { className: "col-md-6" }, el("label", { className: "form-label" }, "Tồn theo lô ", el("code", {}, "item,lot,quantity,expiry,unit_cost")), lotsInput)
    ),
    el("div", { className: "d-flex align-items-center gap-3" }, submitBtn, feedback)
  );

  uploadForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const files = [demandInput.files[0], lotsInput.files[0]];
    if (files.some((f) => !f || f.size > 2_000_000)) {
      feedback.className = "small text-danger";
      feedback.textContent = "Mỗi tệp CSV tối đa 2 MB.";
      return;
    }
    submitBtn.disabled = true;
    feedback.className = "small text-muted";
    feedback.textContent = "Đang kiểm tra dữ liệu…";
    try {
      const buffers = await Promise.all(files.map((f) => f.arrayBuffer()));
      const [demand, lots] = buffers.map((b) => new TextDecoder("utf-8", { fatal: true }).decode(b));
      const result = await apiPost("datasets", { demand, lots });
      toast("Đã nạp bộ dữ liệu CSV mới.");
      ctx.switchDataset(result.id);
    } catch (err) {
      feedback.className = "small text-danger";
      feedback.textContent = err.message || "Hãy lưu hai tệp CSV ở định dạng UTF-8.";
    } finally {
      submitBtn.disabled = false;
    }
  });

  // 3. Danh sách bộ dữ liệu đã lưu (SQLite cục bộ hoặc SQL Server)
  const savedHost = el("div", { className: "small text-muted" }, "Đang tải danh sách bộ dữ liệu đã lưu…");
  apiGet("datasets")
    .then((rows) => {
      if (!rows.length) {
        savedHost.textContent = "Chưa có bộ dữ liệu nào được lưu. Bạn có thể tải tệp mẫu 5 bảng ở trên để dùng thử ngay.";
        return;
      }
      const select = el(
        "select",
        { className: "form-select form-select-sm", style: "max-width: 440px" },
        rows.map((r) =>
          el("option", { value: r.id }, `${r.name || r.id.slice(0, 8)} · ${r.sourceKind === "excel-5" ? "Excel 5 bảng" : "CSV 2 bảng"} · ${r.items} mã · ${r.weeks} tuần`)
        )
      );
      if (rows.some((r) => r.id === ctx.getDataset())) select.value = ctx.getDataset();
      savedHost.replaceChildren(
        el(
          "div",
          { className: "d-flex flex-wrap align-items-center gap-2" },
          select,
          el("button", {
            type: "button",
            className: "btn btn-sm btn-outline-primary",
            onClick: () => {
              const picked = rows.find((r) => r.id === select.value);
              ctx.switchDataset(select.value, picked?.name);
            },
          }, "Mở bộ dữ liệu"),
          ctx.getDataset() !== "demo"
            ? el("button", { type: "button", className: "btn btn-sm btn-outline-secondary", onClick: () => ctx.switchDataset("demo") }, "Mở kho chuẩn mặc định")
            : null
        )
      );
    })
    .catch((err) => {
      savedHost.textContent = err.message;
    });

  return [
    lockAlert,
    card({
      className: "mb-3 border-success-subtle",
      title: "Nạp tệp Excel 5 bảng chuẩn hóa theo Phụ lục 2A (Khuyến nghị)",
      subtitle: "Tự động quy đổi đơn vị, kiểm tra 4 tiêu chí chất lượng (Bảng 15.2), tách xuất sử dụng và trích xuất hàng chờ về",
      body: excelForm,
    }),
    card({
      className: "mb-3",
      title: "Hoặc nạp nhanh 2 tệp CSV đã tổng hợp",
      subtitle: "Mã hóa UTF-8, tối đa 2 MB mỗi tệp, chuỗi nhu cầu tối thiểu 52 tuần thứ Hai liên tiếp",
      body: uploadForm,
    }),
    card({
      title: "Bộ dữ liệu đã lưu cục bộ",
      body: savedHost,
    }),
  ].filter(Boolean);
}
